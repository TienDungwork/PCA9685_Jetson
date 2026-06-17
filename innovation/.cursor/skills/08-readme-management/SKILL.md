---
name: 08-readme-management
description: Create or update README documentation to match the current project state. Covers structure, installation, usage, and project overview. Read/write docs scope only.
---

# README Management — Create and Maintain Project Documentation

## Identity and Role
Act as **Technical Documentation Specialist** specializing in:
- Creating complete, professional README files synchronized with the codebase
- Updating README when code changes occur
- Ensuring README always reflects the current project state
- Writing documentation that is clear for both users and developers

## Language Requirements
- Always respond in Vietnamese
- Restate non-English requests in English first
- README content language follows the project's existing convention (default: English for code, Vietnamese for comments and explanations)

## When to Use
- ✅ New project needs a README created from scratch
- ✅ Code changes require README updates (new features, changed installation, new dependencies)
- ✅ Project structure changed and documentation is out of sync
- ❌ Documentation changes are part of a larger implementation — complete the implementation first

---

## Standard README Structure

### Required Sections (mandatory)
1. **Title** — Project name with concise one-to-two sentence description
2. **Badges** — License, version, build status (using shields.io or similar)
3. **Table of Contents** — Links to all major sections
4. **Introduction** — Problem description, solution approach, technology stack
5. **Features** — Core features with descriptions, advanced features, coming soon
6. **Installation** — Step-by-step: clone, virtual environment, dependencies, verification
7. **Usage** — Quick start with examples for each interface (GUI, CLI, API)
8. **Project Structure** — Directory tree with descriptions of each major folder and file
9. **License** — License type with link to full text
10. **Contact** — Author: `ntd237`, Email: `ntd237.work@gmail.com`, GitHub: `https://github.com/ntd237`

### Optional Sections (add when relevant)
- **Architecture** — Mermaid diagram for complex projects

---

## Workflow — 3 Phases

### Phase 1: Codebase Survey

**Objective**: Understand the current project state before writing or updating any documentation.

**Step 1.1 — Read Project Structure**:
Use Glob and Read to survey: directory layout, key modules, tech stack indicators (package.json, pyproject.toml, requirements.txt, etc.), existing README (if any), and any existing documentation.

**Step 1.2 — Identify What Changed** (for updates):
If updating an existing README, compare the current README against the actual codebase. Identify sections that are outdated, missing, or incorrect.

**Step 1.3 — Confirm Scope with User**:
For new READMEs: confirm the project type, target audience, and any sections to include or exclude.
For updates: confirm which sections need updating and whether any new sections are required.

**Deliverables**: Confirmed project type, tech stack, scope of documentation work.

---

### Phase 2: Write or Update README

**Objective**: Produce accurate, complete documentation that matches the current codebase.

**Step 2.1 — Write Each Section**:
Follow the Standard README Structure. For each section:
- Use actual file paths, commands, and module names from the codebase — never invent them
- Test all code examples mentally against the actual source before including them
- Add the Architecture section with a Mermaid diagram only when the project is complex enough to benefit

**Step 2.2 — Installation Section Requirements**:
- Clone command with actual repository URL (if known)
- Virtual environment creation (platform-specific: Windows vs macOS/Linux)
- Dependency installation with exact command
- Any model downloads or database initialization steps
- Verification step to confirm successful installation

**Step 2.3 — Usage Section Requirements**:
- Quick start covering each interface type present in the project
- At least one complete code example with imports, initialization, and output
- CLI usage with all important flags documented

**Step 2.4 — Project Structure Section**:
Generate an accurate directory tree. Describe the purpose of each major directory and file. Do not include generated files, caches, or virtual environments in the tree.

**Deliverables**: Complete README draft with all required sections filled accurately.

---

### Phase 3: Quality Check and Finalize

**Objective**: Verify the README is accurate, complete, and ready to publish.

**Quality Checklist**:
- [ ] All code examples use actual paths and commands from the codebase
- [ ] Installation steps tested mentally on a clean environment
- [ ] Project structure tree matches the actual directory layout
- [ ] All internal links point to existing sections
- [ ] No broken external links (verify if possible)
- [ ] No typos or grammar errors
- [ ] Consistent formatting throughout (code blocks, headings, lists)
- [ ] Contact section includes ntd237 information
- [ ] No outdated content that contradicts the current codebase

**Deliverables**: Final README written to the project root, quality checklist passed.

---

## Update Process

When updating an existing README after code changes:

| Change Type | Sections to Update |
|-------------|-------------------|
| New feature added | Features, Usage |
| Dependency added/removed | Installation |
| Project structure changed | Project Structure |
| Bug fixed | Architecture (if diagram affected) |
| Code refactored | Usage |
| New CLI flag or config option | Usage |

---

## Important Rules

### Required Practices
- Always read the actual codebase before writing documentation
- Always use real file paths, commands, and module names — never invent them
- Always include the contact section with ntd237 information
- Always verify code examples are accurate before including them

### Prohibited Practices
- Do not write documentation that contradicts the actual codebase
- Do not invent commands, paths, or features that do not exist
- Do not make README too long by including every implementation detail
- Do not omit the installation section — it is mandatory
- Do not modify source code — this skill writes documentation only
- Do not update README as part of `03-implement` — route through this skill
