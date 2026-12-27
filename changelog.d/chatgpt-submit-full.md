### Changed

- The ChatGPT directory package points to `/chatgpt/full/mcp`, the profile with every tool.
- `/chatgpt/full/mcp`: `reproduce_workbook` writes the rows it is given and no longer runs another
  tool by name. OpenAI's scan read that argument as a generic executor.
