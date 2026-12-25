// Matchers only. Hooks (cleanup, localStorage) live in ./utils.tsx, which every DOM test
// imports: a top-level afterEach here intermittently ran before Vitest 5.1.2 had created
// the file's suite ("failed to find the current suite") on a busy machine.
import '@testing-library/jest-dom/vitest'
