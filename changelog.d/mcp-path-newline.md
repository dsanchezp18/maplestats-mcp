### Security

- The hosted server refuses every spelling of its address except `/mcp`, `/mcp/`, `/chatgpt/mcp` and
  `/chatgpt/mcp/`. `/mcp%0A` was served without the token, origin, rate and size checks.
