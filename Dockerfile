# syntax=docker/dockerfile:1
FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PIP_NO_CACHE_DIR=1

RUN addgroup --system app && adduser --system --ingroup app app
WORKDIR /code
COPY --chown=app:app requirements.txt requirements.lock /code/
RUN pip install --disable-pip-version-check --require-hashes -r requirements.lock
#RUN apt update && apt install -xy libreoffice
COPY --chown=app:app . /code/
USER app
