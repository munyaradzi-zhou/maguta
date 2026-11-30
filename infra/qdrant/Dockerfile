# Qdrant with the FEWS NET report passage index baked in (read only demo data).
# The build context holds fewsnet_reports.snapshot, written by infra/export_data.sh.
FROM qdrant/qdrant:v1.20.0
COPY fewsnet_reports.snapshot /qdrant/seed/fewsnet_reports.snapshot
# restore the collection from the snapshot at start (the storage is the container's own)
CMD ["./entrypoint.sh", "--snapshot", "/qdrant/seed/fewsnet_reports.snapshot:fewsnet_reports"]
ENV QDRANT__TELEMETRY_DISABLED=true
