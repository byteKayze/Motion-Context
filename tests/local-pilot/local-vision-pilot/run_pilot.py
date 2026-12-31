#!/usr/bin/env python3
import ctypes as C
import errno, hashlib, json, os, resource, signal, struct, subprocess, sys, time, zlib
from pathlib import Path
R=Path(__file__).resolve().parent
E=R/'llama-b13869'/'llama-mtmd-cli'
M=R/'SmolVLM2-500M-Video-Instruct-Q8_0.gguf'
P=R/'mmproj-SmolVLM2-500M-Video-Instruct-Q8_0.gguf'
N=384
S=1073741824
allowed_env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','LC_ALL':'C.UTF-8','LD_LIBRARY_PATH':str(E.parent),'OMP_NUM_THREADS':'2','OPENBLAS_NUM_THREADS':'2','MKL_NUM_THREADS':'2','LLAMA_ARG_OFFLINE':'1'}
lib=C.CDLL('libseccomp.so.2',use_errno=True)
lib.seccomp_init.argtypes=[C.c_uint32];lib.seccomp_init.restype=C.c_void_p
lib.seccomp_syscall_resolve_name.argtypes=[C.c_char_p];lib.seccomp_syscall_resolve_name.restype=C.c_int
lib.seccomp_rule_add.argtypes=[C.c_void_p,C.c_uint32,C.c_int,C.c_uint]
lib.seccomp_load.argtypes=[C.c_void_p];lib.seccomp_load.restype=C.c_int
lib.seccomp_release.argtypes=[C.c_void_p]
def offline():
    for key,value in ((resource.RLIMIT_AS,4*S),(resource.RLIMIT_CPU,85),(resource.RLIMIT_FSIZE,512*1024),(resource.RLIMIT_CORE,0)):
        resource.setrlimit(key,(value,value))
    # The subprocess and all of its descendants cannot create or use sockets.
    deny=0x00050000 | errno.EPERM
    rules=lib.seccomp_init(0x7fff0000)
    if not rules: raise RuntimeError('seccomp_init failed')
    for name in (b'socket',b'socketpair',b'connect',b'accept',b'accept4',b'bind',b'listen',b'sendto',b'sendmsg',b'sendmmsg',b'recvfrom',b'recvmsg',b'recvmmsg',b'io_uring_setup',b'io_uring_enter',b'io_uring_register'):
        nr=lib.seccomp_syscall_resolve_name(name)
        if nr < 0 or lib.seccomp_rule_add(rules,deny,nr,0) != 0: raise RuntimeError('seccomp_rule_add failed '+str(name))
    if lib.seccomp_load(rules) != 0: raise RuntimeError('seccomp_load failed')
    lib.seccomp_release(rules)
def run(id,argv,timeout=55):
    out=R/(id+'.stdout');err=R/(id+'.stderr')
    started=time.perf_counter()
    with out.open('wb') as stdout, err.open('wb') as stderr:
        p=subprocess.Popen(argv,stdin=subprocess.DEVNULL,stdout=stdout,stderr=stderr,cwd=R,env=allowed_env,preexec_fn=offline,start_new_session=True)
        timed=False
        while True:
            pid,status,u=os.wait4(p.pid,os.WNOHANG)
            if pid: break
            if time.perf_counter()-started>timeout:
                timed=True; os.killpg(p.pid,signal.SIGKILL);pid,status,u=os.wait4(p.pid,0);break
            time.sleep(.025)
        p.returncode=os.waitstatus_to_exitcode(status)
    v={'case':id,'exit_code':p.returncode,'timeout':timed,'wall_s':round(time.perf_counter()-started,3),'peak_rss_kib':u.ru_maxrss,'stdout':out.read_text(errors='replace').strip(),'stderr_tail':err.read_text(errors='replace')[-3500:]}
    print(json.dumps(v,ensure_ascii=False),flush=True)
    return v

def synth(name,cx,cy,kind,fg):
    def chunk(t,data): return struct.pack('!I',len(data))+t+data+struct.pack('!I',zlib.crc32(t+data))
    def pixel(x,y):
        if kind=='disc': on=(x-cx)**2+(y-cy)**2<45**2
        elif kind=='square': on=abs(x-cx)<42 and abs(y-cy)<42
        else: raise ValueError(kind)
        return bytes(fg) if on else b'\xf4\xf4\xf4'
    data=b''.join(b'\x00'+b''.join(pixel(x,y) for x in range(N)) for y in range(N))
    (R/name).write_bytes(b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('!2I5B',N,N,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(data))+chunk(b'IEND',b''))

def main():
    results=[]
    results.append(run('offline-proof',[sys.executable,'-c','import errno,socket\ntry: socket.socket(socket.AF_INET,socket.SOCK_STREAM)\nexcept OSError as e: assert e.errno==errno.EPERM,e; print("AF_INET socket denied (EPERM)")\nelse: raise RuntimeError("network not blocked")'],4))
    assert results[-1]['exit_code']==0
    for n,cx,cy,k,fg in [('f001.png',88,194,'disc',(220,22,32)),('f002.png',295,194,'disc',(220,22,32)),('f003.png',192,82,'square',(18,67,228))]: synth(n,cx,cy,k,fg)
    opts=[str(E),'-m',str(M),'--mmproj',str(P),'--offline','--no-mmproj-offload','-ngl','0','-t','2','-tb','2','-c','1024','-n','36','--temp','0','--seed','7','--no-warmup','--log-colors','off']
    p='What colored shape is shown, and where is it in the picture? Give a short factual answer.'
    q='These pictures are in chronological order. How does the object change position from the first picture to the second? Give a short factual answer.'
    cases=[('image1','f001.png',p),('image2','f002.png',p),('image3','f003.png',p),('sequence12','f001.png,f002.png',q),('sequence21','f002.png,f001.png',q)]
    for id,img,qst in cases:
        results.append(run(id,opts+['--image',img,'-p',qst]))
    (R/'pilot-results.json').write_text(json.dumps(results,indent=2,ensure_ascii=False)+'\n')
    # Consistent 1fps test clip with a left, then a right red circle, no audio.
    movie='visual-only.mp4'
    if not (R/movie).exists():
        manifest='file f001.png\nduration 1\nfile f002.png\nduration 1\nfile f002.png\n'
        (R/'visual-only.concat').write_text(manifest)
        make=run('fixture-video',['/usr/bin/ffmpeg','-hide_banner','-loglevel','error','-f','concat','-safe','1','-i','visual-only.concat','-t','2','-vf','fps=1','-threads','2','-c:v','libx264','-preset','ultrafast','-pix_fmt','yuv420p','-an',movie],10)
        assert make['exit_code']==0, make
    results.append(run('video12',opts+['--video',movie,'--video-fps','1','--video-timestamp-interval','1000','-p',q]))
    (R/'pilot-results.json').write_text(json.dumps(results,indent=2,ensure_ascii=False)+'\n')
if __name__=='__main__': main()
