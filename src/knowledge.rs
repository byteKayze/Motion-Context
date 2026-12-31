//! Offline bilingual retrieval over a reviewed local technique corpus.
use serde::Deserialize;
use serde_json::{Value, json};
use std::collections::BTreeSet;

#[derive(Deserialize)]
struct Entry {
    tags: Vec<String>,
    title: String,
    guidance: String,
    primary_source: String,
    category: String,
}
const CORPUS: &str = include_str!("../assets/motion-knowledge.json");
fn words(s: &str) -> BTreeSet<String> {
    s.to_lowercase()
        .split(|c: char| !c.is_alphanumeric())
        .filter(|s| !s.is_empty())
        .map(str::to_string)
        .collect()
}
fn similarity(a: &str, b: &str) -> f64 {
    if a == b {
        return 1.0;
    }
    let x = a.chars().count();
    let y = b.chars().count();
    if x >= 4 && y >= 4 && (a.starts_with(b) || b.starts_with(a)) {
        return 0.65;
    }
    if x >= 6 && y >= 6 && a.chars().take(5).eq(b.chars().take(5)) {
        return 0.35;
    }
    0.0
}
fn match_score(term: &str, set: &BTreeSet<String>) -> f64 {
    set.iter().map(|w| similarity(term, w)).fold(0.0, f64::max)
}
pub fn search(query: &str) -> Value {
    let entries: Vec<Entry> = serde_json::from_str(CORPUS).expect("validated embedded corpus");
    let stop = [
        "a",
        "an",
        "and",
        "or",
        "to",
        "of",
        "in",
        "the",
        "how",
        "what",
        "is",
        "как",
        "что",
        "и",
        "в",
        "на",
        "с",
        "для",
        "по",
        "из",
        "это",
        "сделать",
    ];
    let terms = words(query)
        .into_iter()
        .filter(|w| !stop.contains(&w.as_str()) && w.chars().count() >= 2)
        .take(32)
        .collect::<Vec<_>>();
    struct Index {
        tags: BTreeSet<String>,
        title: BTreeSet<String>,
        guide: BTreeSet<String>,
    }
    let indices = entries
        .iter()
        .map(|e| Index {
            tags: words(&e.tags.join(" ")),
            title: words(&e.title),
            guide: words(&e.guidance),
        })
        .collect::<Vec<_>>();
    let mut scores = Vec::new();
    for (i, index) in indices.iter().enumerate() {
        let mut score = 0.0;
        for term in &terms {
            let df = indices
                .iter()
                .filter(|s| match_score(term, &s.tags) > 0.0 || match_score(term, &s.title) > 0.0)
                .count() as f64;
            let idf = (1.0 + (indices.len() as f64 - df + 0.5) / (df + 0.5)).ln();
            let tag = match_score(term, &index.tags);
            let title = match_score(term, &index.title);
            let guide = match_score(term, &index.guide);
            score += idf * (tag * 4.0 + title * 2.5 + guide * 0.25);
        }
        if score > 0.0 {
            scores.push((i, score));
        }
    }
    scores.sort_by(|(ai, a), (bi, b)| b.total_cmp(a).then(ai.cmp(bi)));
    let matches=scores.into_iter().take(6).map(|(i,score)|{let e=&entries[i];json!({"title":e.title,"category":e.category,"guidance":e.guidance,"primary_source":e.primary_source,"relevance_score":(score*100.0).round()/100.0})}).collect::<Vec<_>>();
    json!({"matches":matches,"corpus_entries":entries.len(),"note":"Local curated guidance from linked primary sources; lexical retrieval only. Inspect actual media separately. No source-specific reference assets or web crawling."})
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn corpus_and_bilingual_retrieval() {
        let e: Vec<Entry> = serde_json::from_str(CORPUS).unwrap();
        assert_eq!(e.len(), 40);
        assert!(
            e.iter()
                .all(|x| x.primary_source.starts_with("https://") && !x.tags.is_empty())
        );
        let a: Value =
            serde_json::from_str(include_str!("../tests/fixtures/knowledge/acceptance.json"))
                .unwrap();
        let mut top = 0;
        let mut top3 = 0;
        for row in a.as_array().unwrap() {
            let result = search(row["query"].as_str().unwrap());
            let matches = result["matches"].as_array().unwrap();
            let expected = &row["expected_title"];
            if matches.first().is_some_and(|x| &x["title"] == expected) {
                top += 1;
            }
            if matches.iter().take(3).any(|x| &x["title"] == expected) {
                top3 += 1;
            } else {
                eprintln!(
                    "Miss {} -> {:?}",
                    row["query"],
                    matches
                        .iter()
                        .take(3)
                        .map(|x| &x["title"])
                        .collect::<Vec<_>>()
                );
            }
        }
        assert_eq!(top3, 22);
        assert!(top >= 18, "top1={top}");
        eprintln!("Bilingual retrieval: top1 {top}/22 top3 {top3}/22");
        assert_eq!(search("zzzzqqq")["matches"].as_array().unwrap().len(), 0);
    }
}
