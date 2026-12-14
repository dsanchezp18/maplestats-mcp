# Google Connected Apps domain verification

MapleStats uses the same public MCP endpoint for Google Connected Apps and
other clients: `https://mcp.maplestats.danielstats.io/mcp`.

Google's [registration guide, step 3](https://developers.google.com/connected-apps/gpc/perform-the-steps#step_3_enter_your_mcp_endpoint_and_verify_domain_ownership)
requires an HTTPS JSON challenge at
`/.well-known/google-connected-apps`, returning 200 without redirects.
This is separate from OpenAI's plain-text challenge.

1. Request preview access if necessary at [Google Connected Console](https://connected.google.com/).
   An account owner or administrator must accept the program agreement.
2. Create the connected app, enter the full MCP endpoint, and download
   `google-connected-apps.json` from the domain verification card if the
   domain is not already verified.
3. Set `MAPLE_GOOGLE_CONNECTED_APPS_TOKEN` on the Azure Container App to
   the token string inside `verification_tokens`, not the JSON file or
   its surrounding quotes. Deploy the updated server and apply that
   environment setting. Do not commit the actual token.
4. Check the public response (do not follow redirects):

   ```sh
   curl -i https://mcp.maplestats.danielstats.io/.well-known/google-connected-apps
   ```

   Expect HTTP 200, `Content-Type: application/json`, and a body such as
   `{"verification_tokens": ["YOUR_VERIFICATION_TOKEN"]}` with the exact
   downloaded token. The route serves 404 if the setting is absent or blank.
   Do not change `MAPLE_OPENAI_APPS_CHALLENGE`.
5. Return to Connected Console and select **Verify domain**. A green
   verified indicator is required before proceeding to access credentials
   and tool discovery. Domain verification is not publication or approval.

The route exposes only the configured public challenge, not the MCP
bearer token or any other credentials.
