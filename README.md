# AIOps Agent

A proof of concept for investigating Kubernetes incidents with an AI agent, developed
incrementally for an Information Systems Engineering final degree project.

When running the Docker image, mount your configuration file at `/app/config.yaml`
with read-only access. Docker Compose mounts `./docker/config.yaml` there.
