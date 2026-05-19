# Limitations & Disclaimer

## PoC Limitations

This Proof of Concept was developed within a limited timeline and controlled environment. The following limitations apply:

### Functional Limitations
- **In-memory ticket store**: Support tickets are stored in a Python list in server memory. All tickets are lost when the server restarts. A production system would require a persistent database or integration with a real ticketing platform (e.g., ServiceNow, Jira).
- **No authentication or authorization**: The system does not implement user login, SSO, or role-based access control. Any user can access the chat and ticketing endpoints.
- **No persistent session storage**: Conversation history is stored in server memory and is lost on restart.
- **Small knowledge base**: The system was tested with approximately 10–15 IT helpdesk documents. Behavior with a significantly larger corpus has not been validated.

### Technical Limitations
- **Temporary AWS credentials**: The system uses temporary AWS credentials that expire periodically. Credentials must be manually refreshed in the `.env` file.
- **No automated testing**: The PoC does not include an automated test suite. Validation was performed through manual testing and live demonstration.
- **No load testing**: The system has not been tested under concurrent user load.
- **Single-server deployment**: The PoC runs on a single server instance with no horizontal scaling, load balancing, or high availability configuration.
- **Confidence threshold tuning**: The 0.70 confidence threshold was set empirically and may need adjustment for different document sets or query patterns.

### Integration Limitations
- **Mock ticketing system**: The ticketing service simulates ticket creation without connecting to a real helpdesk platform.
- **No email notifications**: The system collects user email addresses but does not send confirmation or follow-up emails.
- **No admin dashboard**: Escalated tickets can only be viewed via the API endpoint (`/api/v1/tickets/`), not through a dedicated admin interface.

---

## Disclaimer

This repository contains code and supporting materials developed as part of a Mississippi Artificial Intelligence Innovation Hub Proof of Concept project. The contents are provided for prototype demonstration purposes. They are not production ready by default and may include simplified workflows, incomplete security guardrails, placeholder integrations, or reduced controls appropriate only for a Proof-of-Concept environment.

Production consideration would require a separate review for architecture, cybersecurity, privacy, accessibility, performance, maintainability, support ownership, governance, and agency operational fit.
