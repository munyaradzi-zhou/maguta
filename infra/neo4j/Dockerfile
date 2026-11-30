# Neo4j with the Maguta knowledge graph baked in (read only demo data).
# The build context holds neo4j.dump, written by infra/export_data.sh.
FROM neo4j:5.26.34-community
COPY neo4j.dump /dumps/neo4j.dump
# /data is a volume in the base image and is discarded after each build step, so the graph
# is loaded there and copied to /graph in the same step, and Neo4j is pointed at /graph.
RUN neo4j-admin database load neo4j --from-path=/dumps --overwrite-destination=true \
    && cp -a /data /graph && chown -R neo4j:neo4j /graph && rm -rf /dumps
ENV NEO4J_server_directories_data=/graph
