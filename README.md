# AIOps Agent

A proof of concept for investigating Kubernetes incidents with an AI agent, developed
incrementally for an Information Systems Engineering final degree project.

The API accepts incident reports at `POST /incidents` and Alertmanager notifications
at `POST /webhooks/alertmanager`. The agent gathers evidence from the cluster
through a Kubernetes Model Context Protocol (MCP) server. Its diagnosis identifies
the probable cause, cites the supporting evidence, and recommends next steps.

When running the Docker image, mount your configuration file at `/app/config.yaml`
with read-only access. Docker Compose mounts `./docker/config.yaml` there.
