# Engineering Conventions & Agent Constraints

## Strict Prohibitions
- NEVER use fake mock endpoints or placeholder `pass` logic in production routes.
- NEVER block FastAPI event loops with synchronous heavy tasks; use Celery background tasks.
- NEVER rely on LLM for mathematical verification; validation must be executed via Python code.

## Code Standards
- Backend: FastAPI, async Motor driver for MongoDB, Pydantic v2 for data parsing.
- Always implement explicit HTTP exception codes (400, 404, 422, 500) and informative JSON errors.
- Logging: Use standard Python `logging` or `loguru` to trace processing stages.