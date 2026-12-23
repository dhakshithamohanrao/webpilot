# The open model behind an OpenAI-compatible address. Needs an NVIDIA GPU with 24 GB.
FROM vllm/vllm-openai:v0.35.0
COPY serve.sh /serve.sh
ENTRYPOINT ["bash", "/serve.sh"]
