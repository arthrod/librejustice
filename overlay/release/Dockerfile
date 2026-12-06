ARG PACKAGED_IMAGE
FROM ${PACKAGED_IMAGE}
USER root
RUN apt-get update && apt-get install -y --no-install-recommends python3-psycopg && rm -rf /var/lib/apt/lists/*
USER 1000:1000
