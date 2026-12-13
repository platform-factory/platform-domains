FROM python:3.13-slim
COPY server.py /app/server.py
USER 65532:65532
EXPOSE 8080
ENTRYPOINT ["python", "-IBu", "/app/server.py", "--host", "0.0.0.0"]
