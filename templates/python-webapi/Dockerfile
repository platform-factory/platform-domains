# Installs the libraries. Nothing else from this stage reaches the final image.
FROM ubuntu:24.04 AS build
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends python3-pip
COPY requirements.txt ./
# Every library must match its checksum in requirements.txt.
RUN pip install --no-cache-dir --no-deps --require-hashes --only-binary :all: --target /out -r requirements.txt

# Ubuntu's slim Python image. It has no shell and no package manager.
FROM ubuntu/python:3.12-24.04_stable
WORKDIR /app
COPY --from=build /out/ /app/lib/
COPY src/ /app/
ENV PYTHONPATH=/app/lib PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 1654
EXPOSE 8080
ENTRYPOINT ["python3", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]
