# 2. Deterministic mock LLM by default

Status: accepted

The demo and tests must run offline and reproducibly. When no GROQ_API_KEY is set (LLM_PROVIDER=auto) a rule-based provider extracts signals (DPD, missed installments, turnover drop, rating changes...) and returns schema-valid reports. Groq stays available with the same output contract.
