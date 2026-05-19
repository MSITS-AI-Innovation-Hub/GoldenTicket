# Testing & Evaluation

## Validation Approach

This PoC was validated through a combination of manual testing, live demonstrations, and structured query testing. No automated test suite was implemented due to the prototype nature of the project.

## Testing Methods

### 1. Manual Query Testing
The team tested the system with a range of IT helpdesk queries during development:
- **In-scope queries**: "How do I reset my password?", "How to restore ScanSnap connection", "How to update docking station firmware"
- **Off-topic queries**: "What's the weather?", "Tell me a joke" — verified that intent classification correctly rejects these
- **Greeting queries**: "Hello", "Hi there" — verified that the system returns a friendly greeting without invoking the RAG pipeline
- **Ambiguous queries**: "It's not working" — verified that the clarification loop asks follow-up questions

### 2. Escalation Flow Testing
- Verified that queries with confidence scores below 0.70 trigger `needs_user_info: true`
- Verified that the frontend correctly displays the escalation form
- Verified that submitting the form creates a ticket via `/api/v1/chat/escalate`
- Verified duplicate ticket prevention for the same user

### 3. Live Showcase Demonstration
The system was demonstrated live at the **MS AI Innovation Hub Showcase** (May 5, 2026) at the Mississippi Sports Hall of Fame. The demo included:
- Real-time query answering from MDA's internal IT documentation
- Intent classification across all four categories
- Full escalation flow from low-confidence answer to ticket creation
- Citation display showing source documents

## Key Observations

| Area | Observation |
|---|---|
| Intent Classification | Accurately routes greetings, off-topic, and IT queries in tested scenarios |
| Document Retrieval | Successfully retrieves relevant chunks for queries covered by the knowledge base |
| Confidence Scoring | Correctly flags low-confidence answers and triggers escalation |
| Escalation Flow | End-to-end ticket creation works as designed |
| Session Memory | Follow-up questions are correctly contextualized using conversation history |

## Limitations of Testing

- Testing was performed manually with a limited set of queries; no automated regression suite exists.
- The knowledge base contained a small number of IT documents (approximately 10–15 documents). Accuracy at scale has not been validated.
- Load testing and concurrent user testing were not performed.
- Confidence scoring thresholds (0.70) were tuned empirically and may need adjustment with a larger knowledge base.
