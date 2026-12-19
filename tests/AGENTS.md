# Tests

- Write only critical integration tests in `tests/{module_name}/integration/`.
  Do not add unit, end-to-end, or other test types.
- Cover only failures that could break a core workflow, corrupt data, or
  bypass access controls. If no such risk exists, skip the test.
- Prefer extending an existing scenario. Add the fewest cases needed to
  cover distinct risks.
- Exercise real components together. Use real PostgreSQL for database
  behavior. Assert observable results and persisted state where relevant.
