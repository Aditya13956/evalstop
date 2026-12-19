# Security

**Website:** a static page with no server, login, cookies, analytics or third-party scripts. A content security policy blocks it from making network requests, so pasted scores cannot be uploaded.

**Python package:** no dependencies and no network calls of its own. `evalstop run` executes the two commands you give it, with your permissions. Only run commands you trust.

**GitHub Action:** it runs code from the pull request. Use the `pull_request` trigger, not `pull_request_target`, and pin the action to a commit SHA.

To report a problem privately, open **Security > Report a vulnerability** on GitHub if it is available. Otherwise open an issue asking for a private contact, without the details.
