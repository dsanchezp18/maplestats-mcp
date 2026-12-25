### Security

- `/chatgpt/mcp//` (a second slash) was served without the token, origin, rate and
  concurrency checks. Only `/chatgpt/mcp` and `/chatgpt/mcp/` are served now.
