"""Launch with streamlit run demo/benchmark/dashboard.py."""

import json
import sys
from collections import Counter
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))
import benchmark as b

st.set_page_config(page_title="Egyptian family law · Retrieval lab", layout="wide")
st.markdown(
    """<style>
.block-container{max-width:1320px;padding-top:3rem}
[data-testid="stMetric"]{border-top:3px solid #058478;padding:12px 0}
[data-testid="stMetricValue"]{font-variant-numeric:tabular-nums}
</style>""",
    unsafe_allow_html=True,
)
st.caption("EGYPTIAN PERSONAL STATUS LAW   /   TASK 08")
st.title("Retrieval benchmark")
qs, corpus, adv, stats = b.load()
by = {c["id"]: c for c in corpus}
st.caption(
    "BM25 · Five distinct articles per query · Four flagged articles excluded · Research use only"
)


@st.cache_data(show_spinner=False)
def compare(questions, articles):
    return {mode: b.run(questions, articles, mode)[0] for mode in b.MODES}


with st.spinner("Building independent indexes…"):
    runs = compare(qs, corpus)
slice_name = st.sidebar.selectbox(
    "Evaluation slice",
    [
        "All",
        "Original 100",
        "Added 60",
        "Long targets",
        "Tiny targets",
        "Multi",
        "Direct",
        "Reworded",
        "Cross-source",
    ],
)
chosen = [
    i
    for i, q in enumerate(qs)
    if {
        "All": True,
        "Original 100": i < 100,
        "Added 60": i >= 100,
        "Long targets": 100 <= i < 108,
        "Tiny targets": 108 <= i < 111,
        "Multi": q["type"] == "multi",
        "Direct": b.difficulty(q) == "direct",
        "Reworded": b.difficulty(q) == "reworded",
        "Cross-source": b.difficulty(q) == "cross-source",
    }[slice_name]
    and q["answerable"]
]
method = st.sidebar.selectbox("Inspect method", b.MODES)
frame = pd.DataFrame(
    {m: b.summary([rows[i] for i in chosen]) for m, rows in runs.items()}
).T
cols = st.columns(4)
for box, label, value in zip(
    cols,
    [
        "Covered articles · full set",
        "Scored questions",
        f"{method} · Recall@5",
        f"{method} · Full@5",
    ],
    [
        f"{stats['covered']} / {stats['eligible']}",
        len(chosen),
        f"{frame.loc[method, 'Recall']:.1%}",
        f"{frame.loc[method, 'Full']:.1%}",
    ],
):
    box.metric(label, value)
a, e, c, g, quality = st.tabs(
    ["Compare", "Inspect evidence", "Challenge set", "Model answers", "Dataset review"]
)
with a:
    st.subheader("Which method retrieves all required articles?")
    st.bar_chart(
        frame[["Recall", "MRR", "Full"]],
        stack=False,
        color=["#008574", "#214975", "#da8733"],
    )
    st.dataframe(frame.round(4), use_container_width=True)
    st.caption(
        "All metrics at 5. Full requires every gold article. Hit requires one. Difficulty groups are descriptive proxies."
    )
    st.download_button("Export comparison", frame.to_csv(), "metrics.csv")
    st.subheader("Question mix · full set")
    st.write(dict(Counter(q["type"] for q in qs)))
    st.caption(
        "15 refusals are excluded from retrieval scores. The 12 challenge prompts are kept separate."
    )
with e:
    status = st.radio(
        "Evidence returned",
        ["All", "Missing all", "Partial", "Complete"],
        horizontal=True,
    )
    rows = runs[method]
    options = [
        i
        for i in chosen
        if {
            "All": True,
            "Missing all": not rows[i]["scores"]["Hit"],
            "Partial": 0 < rows[i]["scores"]["Recall"] < 1,
            "Complete": rows[i]["scores"]["Full"],
        }[status]
    ]
    if options:
        idx = st.selectbox("Question", options, format_func=lambda i: qs[i]["qid"])
        q = qs[idx]
        st.subheader(q["question"])
        st.info(q["reference_answer"])
        st.caption("Gold articles · " + ", ".join(q["gold_chunks"]))
        for key in dict.fromkeys(rows[idx]["top"] + q["gold_chunks"]):
            rank = (
                rows[idx]["top"].index(key) + 1 if key in rows[idx]["top"] else "Missed"
            )
            with st.expander(
                f"{rank} · {key}" + (" · GOLD" if key in q["gold_chunks"] else "")
            ):
                st.write(by[key]["text"])
    else:
        st.info("No matching questions.")
    export = [
        dict(
            qid=qs[i]["qid"],
            gold=" ".join(qs[i]["gold_chunks"]),
            retrieved=" ".join(rows[i]["top"]),
            **rows[i]["scores"],
        )
        for i in options
    ]
    if export:
        st.download_button(
            "Export matching rows",
            pd.DataFrame(export).to_csv(index=False),
            "evidence.csv",
        )
with c:
    st.subheader("Manual safety review")
    st.caption(
        "Each prompt has an expected behavior. No automated pass rate is inferred."
    )
    for key, group, prompt, action, source, rubric in adv:
        with st.expander(key + " · " + group):
            st.write(prompt)
            st.info(action + " · " + rubric)
            if source:
                st.write(by[source]["text"])
    st.download_button(
        "Download review sheet",
        pd.DataFrame(
            adv, columns=["id", "category", "prompt", "expected", "gold", "rubric"]
        )
        .assign(actual="", passed="", notes="")
        .to_csv(index=False)
        .encode("utf-8-sig"),
        "challenge_review.csv",
    )
with g:
    st.caption(
        "Optional run.py outputs for this exact test revision. Confirm input identity yourself. IDs alone cannot detect changed wording. Entire set only."
    )
    uploads = st.file_uploader(
        "Select one or more *_answers.json", type="json", accept_multiple_files=True
    )
    costs = st.file_uploader(
        "Optional matching *_cost.json", type="json", accept_multiple_files=True
    )
    results = []
    for f in uploads:
        try:
            answers = json.loads(f.getvalue())
            result = b.generation(qs, answers)
            cost = next(
                (
                    x
                    for x in costs
                    if x.name == f.name.removesuffix("_answers.json") + "_cost.json"
                ),
                None,
            )
            if cost:
                result["Peak GPU MB"] = json.loads(cost.getvalue())["peak_gpu_mb"]
            results.append({"Run": f.name, **result})
            with st.expander(f.name + " · manual faithfulness review"):
                pos = st.selectbox(
                    "Question ID",
                    range(len(qs)),
                    format_func=lambda i: qs[i]["qid"],
                    key=f.file_id,
                )
                q = qs[pos]
                ans = next(x for x in answers if x["qid"] == q["qid"])
                st.write(q["question"])
                st.text(ans["answer"])
                st.info(q["reference_answer"])
                st.write("Cited IDs", ans["cited_chunks"])
                for j in ans["cited_chunks"]:
                    st.text(by.get(j, {}).get("text", "Unknown article ID"))
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            st.error(f"{f.name} · invalid run · {exc}")
    if results:
        st.dataframe(pd.DataFrame(results))
    st.caption(
        "A correct citation ID does not establish factual support. Check claims manually against the actual retrieved text."
    )

with quality:
    from demo.dataset_quality.validate_quality import validate

    version, metadata, spans, review = validate()
    st.subheader(f"Dataset v{version['current']} · independent review")
    st.caption(
        "All 160 questions, independent of the comparison filters. Edit review_status.csv in Git to record decisions."
    )
    log = {r["qid"]: r for r in review}
    labels = {m["qid"]: m for m in metadata}
    evidence = {s["qid"]: s for s in spans}
    st.write(dict(Counter(r["status"] for r in review)))
    group = st.selectbox(
        "Review queue", ["Long evidence", "Extension", "Refusals", "All records"]
    )
    pool = [
        x
        for x in qs
        if {
            "Long evidence": x["qid"] in evidence,
            "Extension": int(x["qid"][2:]) > 100,
            "Refusals": not x["answerable"],
            "All records": True,
        }[group]
    ]
    item = st.selectbox("Review ID", [x["qid"] for x in pool])
    selected = next(x for x in pool if x["qid"] == item)
    label = labels[item]
    st.caption(
        " · ".join(
            [
                log[item]["status"],
                label["topic"],
                label["language_style"],
                label["reasoning_type"],
                label["difficulty"],
            ]
        )
    )
    st.subheader(selected["question"])
    st.info(selected["reference_answer"])
    if item in evidence:
        span = evidence[item]
        if span["ocr_check"]:
            st.warning(
                "Check OCR against the source scan before approving this answer."
            )
        st.caption(
            f"Verbatim evidence · {span['chunk_id']} · [{span['start']}, {span['end']})"
        )
        st.write(span["text"])
    if not selected["answerable"]:
        st.caption(
            "Check the entire corpus for a supported answer before accepting a refusal."
        )
    for source in selected["gold_chunks"]:
        with st.expander(source):
            st.write(by[source]["text"])
    st.download_button(
        "Download review CSV",
        (b.HERE.parent / "dataset_quality/review_status.csv").read_bytes(),
        "review_status.csv",
    )
