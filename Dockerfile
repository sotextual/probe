FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY probe/ ./probe/
COPY bench/ ./bench/
RUN chmod -R a+rX /app \
    && mkdir /results /app/probe-run \
    && chown 10001:10001 /results /app/probe-run

# The offline benchmark uses only the standard library.
USER 10001:10001
ENTRYPOINT ["python", "-m", "bench.run_bench", "--offline"]
CMD ["--bots", "1", "--calls", "10", "--fuzz-reps", "2", "--out", "/results"]
