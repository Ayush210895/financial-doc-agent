# Financial Document Intelligence Agent

An agentic financial research system that answers questions across SEC filings
and structured financial data. It routes each question to the right source:
reranked semantic search for filing narratives or read-only SQL for reported
financial facts and price history.

## Why this project

Financial questions often mix narrative evidence with exact numbers. A single
retrieval pipeline is weak at both. This project separates those paths, exposes
the tool calls used for each answer, and evaluates whether the final response is
supported by the evidence returned by those tools.

## Current status

The core application is implemented and runs locally:

- Filing extraction, chunking, embeddings, and FAISS indexing
- Two-stage retrieval with cross-encoder reranking
- Claude tool-calling router with ticker-scoped filing search
- Read-only Text2SQL over XBRL facts and price history
- A 15-question evaluation set with deterministic checks and LLM-as-judge scoring
- FastAPI endpoints and a Streamlit chat interface
- A Docker image verified through local container testing

Cloud deployment, production observability, adversarial testing, and load testing
are planned work. LoRA fine-tuning is deferred and is not part of the current
implementation.

## System flow

```text
Question
   |
   v
Claude tool-calling router
   |-------------------------------|
   v                               v
search_filings                query_financials
FAISS candidate search        read-only SQLite SQL
cross-encoder reranking       XBRL facts + price history
   |                               |
   |---------------|---------------|
                   v
          grounded final answer
          + visible tool trace
```

The filing corpus covers JPMorgan Chase, Goldman Sachs, Bank of America, Wells
Fargo, and UBS. Structured US-GAAP facts are available for the U.S. issuers;
UBS is intentionally treated as an abstention case for US-GAAP XBRL questions.

## Evaluation evidence

The evaluation harness covers narrative, cross-company comparison, numeric, and
intentional-abstention questions.

- Ticker grounding is checked from the actual tool-call trace.
- A known JPMorgan revenue question has deterministic regression checks.
- LLM-as-judge scores faithfulness and relevance against retrieved tool evidence.
- SQL-backed numeric answers scored 5/5 for faithfulness in the final recorded runs.
- Narrative answers remained variable, generally scoring 2-4/5 because short
  filing excerpts can omit context. This is a documented limitation, not a
  production-readiness claim.

The next retrieval improvement would be section-aware retrieval or richer
context windows rather than additional prompt-only tuning.

## API

`GET /health` returns service status.

`POST /query` accepts a question and returns the answer plus the tools selected
by the agent.

```json
{
  "question": "Compare JPMorgan and Bank of America's approach to credit risk."
}
```

## Run locally

Create a virtual environment, install the dependencies, and set an Anthropic API
key:

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
export ANTHROPIC_API_KEY="your-key"
```

Start the API:

```bash
uvicorn src.api.main:app --reload
```

In another terminal, start the interface:

```bash
streamlit run src/ui/app.py
```

The Streamlit interface expects the API at `http://localhost:8000` and shows the
tool calls used for each answer.

## Example questions

- What was JPMorgan's net income in 2025?
- Compare JPMorgan and Bank of America's approach to credit risk.
- What are Wells Fargo's main regulatory risk factors?
- What was UBS's net income according to US-GAAP XBRL filings?

## Stack

Python, Anthropic Claude API, FAISS, sentence-transformers, cross-encoder
reranking, SQLite, FastAPI, Streamlit, Docker, scikit-learn, and XGBoost.

## Known limitations

- The application is a local demo, not a publicly hosted production service.
- Narrative faithfulness is less consistent than structured numeric grounding.
- SQL generation is restricted to `SELECT`, but stronger query validation and
  production security controls remain future work.
- The corpus and structured schema cover a bounded set of companies and metrics.

## Roadmap

- Add structured latency, token, and cost logging
- Add CI evaluation gates
- Test prompt injection and other adversarial inputs
- Run concurrency and load tests
- Deploy the verified container to a managed cloud service
