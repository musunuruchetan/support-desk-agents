FROM python:3.13-slim

RUN useradd --create-home app
WORKDIR /app

COPY pyproject.toml README.md ./
COPY supportdesk ./supportdesk
RUN pip install --no-cache-dir -e .

COPY app.py ./
COPY policies ./policies
COPY assets ./assets
COPY .streamlit ./.streamlit

USER app
# Download the small search model now, so the first start does not have to.
RUN python -c "from chromadb.utils.embedding_functions import DefaultEmbeddingFunction as E; E()(['ready'])"

CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.headless=true"]
