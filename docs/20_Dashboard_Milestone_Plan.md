# Dashboard milestone plan

Status: planning direction, not a claim that these features are complete. The desired milestone is a coherent dashboard experience; scope and delivery timing must be refined as experiments establish feasibility.

## Product goal

An authenticated user registers resources, selects some or all of them, and creates one durable, cited knowledge artifact. A knowledge artifact is also called a **memory chip**: it is reusable knowledge drawn from the selected resources, not merely a short summary. Users can reopen it and use it across the dashboard's experiences.

## Intended dashboard journey

1. Register supported sources and select the ones to include in a single creation run.
2. Extract and normalize their content, create a structured knowledge artifact, and preserve citations to exact saved source versions and available locations.
3. Read the artifact and export it into useful formats; select and verify initial formats during design.
4. Attach one or more memory chips to chat, swap or remove them, and retrieve relevant knowledge to answer with citations. Historical answers should retain their source scope.
5. Render a polished web view of an artifact and explicitly create a shareable link that expires after 24 hours. The expiry applies to the link, not deletion of the artifact or its private view.

The dashboard, future mobile experience, integrations, and agent tools should use the same authenticated backend and ownership rules. Slack connectors and MCP access are future continuations after the core API; they are not required for this dashboard milestone.

## Current chat's focus

The current chat focuses on **knowledge artifact creation and its exports**. Chat, retrieval, the web view, and expiring sharing remain part of the wider dashboard goal and may be handled in other chats or later work. Design the artifact so those future capabilities can use versioned, source-linked knowledge without treating them as implemented.

For the present experiments, compare parsing-first approaches for supported sources and use a common Markdown representation where useful. Preserve tables, links, equations, reading order, and location information as far as the chosen parser reliably supports them; report omissions rather than inventing content. Images and scanned pages are future capabilities, not current experimental scope. Whether Markdown reduces model token use or cost is a hypothesis to measure, not an established guarantee. Decide what evidence and source versions must be retained before deleting any intermediate Markdown.

## Acceptance direction

- An owner can select multiple extracted resources, create and reopen a reusable artifact, and resolve citations to the pinned source versions and available locators.
- Exports identify the artifact version and preserve the supported structure and source references; initial formats and their fidelity requirements need agreement.
- For the wider milestone, a user can attach and swap memory chips in a cited chat and create a share link that expires after 24 hours.
- Validate ownership, failures, retries, duplicate requests, and atomic publication; measure extraction and citation quality with representative documents.
- Report what is implemented and verified separately from planned features, including any mocked or environment-dependent checks.

No implementation approval, commit, or push is implied by recording this plan.
