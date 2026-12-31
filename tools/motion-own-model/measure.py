#!/usr/bin/env python3
"""Measure one command and its direct children's peak RSS, without shell."""
import json, os, sys, time, resource
t=time.perf_counter()
p=os.fork()
if p==0:
    os.execvp(sys.argv[1], sys.argv[1:])
_,status,usage=os.wait4(p,0)
print(json.dumps({"wall_seconds":time.perf_counter()-t,"peak_rss_kib":usage.ru_maxrss,
    "user_seconds":usage.ru_utime,"system_seconds":usage.ru_stime,"exit":os.waitstatus_to_exitcode(status)}),file=sys.stderr)
sys.exit(os.waitstatus_to_exitcode(status))
