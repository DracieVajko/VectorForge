# Agent quickstart

1. Download and install VectorForge.
2. Tell your agent: *"set up VectorForge"*.

The agent then runs, from the install folder (see `AGENTS.md` for where it is):

```
vectorforge-sidecar agent doctor
vectorforge-sidecar agent setup --profile recommended          # shows the plan
vectorforge-sidecar agent setup --profile recommended --yes    # does it
vectorforge-sidecar agent integrate all --write                # MCP server + skill
```

Restart the harness so it loads the `vectorforge` MCP server, then ask for
things like *"vectorize C:\pics\logo.png to SVG and PDF"*.

API providers are optional (VectorForge runs locally). To add one without
pasting the key anywhere:

```
vectorforge-sidecar agent providers set openai --base-url https://api.openai.com/v1 --key-env OPENAI_API_KEY
vectorforge-sidecar agent providers set mykey --base-url https://... --ask   # prompt window
vectorforge-sidecar agent providers test openai
```

To undo the registration: `vectorforge-sidecar agent integrate all --remove`.
