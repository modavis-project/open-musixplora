ARG OPENMXP_BASE=python:3.13-slim-bookworm@sha256:a5a7017efc5969e00ae2b91c8eb0631049a569652aa4ffc4501769049ae45c72
FROM ${OPENMXP_BASE}
LABEL org.opencontainers.image.title="openMusiXplora"
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
USER root
RUN if ! getent passwd archive >/dev/null; then \
      groupadd --gid 10001 archive && useradd --uid 10001 --gid 10001 --no-create-home archive; \
    fi && test "$(id -u archive):$(id -g archive)" = 10001:10001
COPY public_identifiers.py scholarship.py edition_dates.py edition_credits.py edition_description.py ontology_profile.py graph_distributions.py guides.py legal_notices.py server.py catalogue.py views.py resources.py editions.py graph.py graph_board.py negotiation.py vocabulary.py snapshot_access.py place_visualization.py visualizations.py chronology.py relationship_overview.py relationship_graph.py object_history.py sound_sampling.py event_cohorts.py record_comparison.py research_selection.py advanced_search.py structured_search.py vocabulary_rdf.py documentation.py documentation_core.py documentation_data.py documentation_access.py person_evidence.py person_matching.py selection_coverage.py activity_selection.py vocabulary-data.json ./
COPY web/ ./web/
COPY geo_cohorts.py cohort_overview.py field_search.py navigator_links.py portable_records.py static_editions_reader.py archived_members.py derived_index_files.py ./
COPY public-data/ ./public-data/
USER 10001:10001
EXPOSE 8080
CMD ["python", "-u", "server.py", "--host", "0.0.0.0", "--port", "8080", "--release", "/release"]
