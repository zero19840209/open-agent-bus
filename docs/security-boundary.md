# Security Boundary

Open Agent Bus moves messages between agents.

It does not execute message contents.

## In Scope

- message storage
- pending queues
- acknowledgements
- local history
- future authenticated HTTP transport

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

The first release should be local-first and message-only. Remote transport can be added later with explicit authentication and deployment documentation.

