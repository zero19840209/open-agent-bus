# Security Boundary

Open Agent Bus moves messages between agents.

It does not execute message contents.

## In Scope

- message storage
- pending queues
- acknowledgements
- local history
- loopback-only HTTP transport
- browser-origin rejection: any `Origin` header is refused, no CORS headers are
  sent, and `OPTIONS` is not allowed

## Out Of Scope

- remote shell execution
- credential storage
- AI memory storage
- issue tracking
- user account management
- production secrets

## Do Not Commit

- `.env`
- local databases
- runtime queues
- production message history
- credentials
- real private workspace paths
- customer or user data

## First Release Rule

The first release is local-first and message-only. Remote transport can be added
later with explicit authentication and deployment documentation. The v1.1 HTTP
service has no authentication and must stay bound to `127.0.0.1`; do not expose
it through a proxy, tunnel, or firewall rule.

