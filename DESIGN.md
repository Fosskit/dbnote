# DBNote Design System

DBNote is a desktop-first database IDE and SQL notebook built with Vue 3, TypeScript, Tailwind CSS v4, and CodeMirror 6. All surfaces, interactive states, typography, and charts are driven by CSS custom properties (`--dbn-*`) controlled by `frontend/src/composables/useTheme.ts` and `frontend/src/style.css`.

## Theme Modes & Token Architecture

- **Mode attribute**: `<html data-theme-mode="dark | light">` (initialized early in `frontend/index.html` and synced by `useTheme.ts`).
- **Tailwind dark variant**: `@custom-variant dark (&:where([data-theme-mode="dark"], [data-theme-mode="dark"] *));` so `dark:` utilities always match the app theme rather than OS `prefers-color-scheme`.
- **Gray scales**: `neutral`, `zinc` (default), `slate`, `stone`.
- **Accents**: `indigo` (default), `blue`, `emerald`, `amber`, `rose`, `violet`.

### Core CSS Variables

| Token | Purpose |
|---|---|
| `--dbn-canvas` | App background behind docked panels |
| `--dbn-rail` | Titlebar, activity rail, and status footer |
| `--dbn-panel` | Docked panel and main editor surface |
| `--dbn-elevated` | Headers, menus, modals, and tooltips |
| `--dbn-input` | Form inputs, code editor, and inline cells |
| `--dbn-border` | Hairline 1px borders |
| `--dbn-text` / `--dbn-muted` | Primary and secondary text |
| `--dbn-accent` / `--dbn-accent-hover` / `--dbn-accent-soft` | Primary action, hover, and active selection tint |
| `--dbn-hover` / `--dbn-hover-subtle` / `--dbn-divider` | Theme-aware hover fills and toolbar dividers |
| `--dbn-chart-1` .. `--dbn-chart-8` | Light/dark contrast-safe chart series palette |
| `--dbn-radius-panel` / `--dbn-radius-control` / `--dbn-radius-input` | Corner radius presets (`sharp`, `subtle`, `rounded`, `soft`) |
| `--dbn-font-sans` / `--dbn-font-mono` / `--dbn-font-khmer` | General UI, monospace SQL/data, and Khmer Unicode fonts |

### Semantic Utility Classes

- Surfaces: `.dbn-canvas`, `.dbn-rail`, `.dbn-panel`, `.dbn-panel-card`, `.dbn-elevated`, `.dbn-input`, `.dbn-border`, `.dbn-muted`, `.dbn-track`, `.dbn-surface-subtle`
- Interactive states: `.dbn-hover`, `.dbn-hover-subtle`, `.dbn-option-hover`, `.dbn-accent-btn`, `.dbn-btn-success`, `.dbn-btn-info`, `.dbn-btn-danger`, `.dbn-accent-active`, `.dbn-divider`
- Semantic alerts & status: `.dbn-alert-error`, `.dbn-alert-success`, `.dbn-alert-warning`, `.dbn-badge-prod`, `.dbn-text-info`, `.dbn-text-success`, `.dbn-text-danger`, `.dbn-text-warning`, `.dbn-text-violet`, `.dbn-text-indigo`, `.dbn-row-inserted`

## Shared UI Primitives

- **`AppModal.vue`** (`frontend/src/components/ui/AppModal.vue`): Standard teleported modal with `role="dialog"`, `aria-modal="true"`, Escape dismissal, Tab/Shift+Tab focus trap, and focus restoration.
- **`AppSelect.vue`** (`frontend/src/components/ui/AppSelect.vue`): Accessible `listbox` dropdown with `aria-haspopup`, `aria-expanded`, `role="option"`, and Arrow/Home/End/Enter/Escape keyboard navigation.
- **`AppContextMenu.vue`** (`frontend/src/components/ui/AppContextMenu.vue`): Teleported context menu with `role="menu"`, `role="menuitem"`, and keyboard navigation.
- **`AppCheckbox.vue`** (`frontend/src/components/ui/AppCheckbox.vue`): Custom `<button role="checkbox" :aria-checked>`.
- **`AppTooltip.vue`** (`frontend/src/components/ui/AppTooltip.vue`): Global `[title]` tooltip that preserves `aria-label` and binds `aria-describedby` while active.
- **`AppIcon.vue`** (`frontend/src/components/ui/AppIcon.vue`): Offline-first Lucide icon mapping with optional Iconify set switching (`mdi`, `heroicons`, `fa6-solid`, `solar`).
- **`DockPanelHost.vue`** (`frontend/src/components/layout/DockPanelHost.vue`): Multi-zone dockable panel container with `touch-action: none` splitters, `pointercancel`/`blur` cleanup, keyboard zone cycling, and responsive `< 768px` drawer fallback.

## Accessibility & Performance Rules

- Never use dark-only Tailwind utilities (`hover:bg-white/*`, `bg-zinc-950`, `text-zinc-*`) or dark-tuned `text-*-400` in shared components; use `--dbn-*` tokens and semantic `.dbn-text-*` / `.dbn-btn-*` classes.
- Keep interactive icon/close targets at `>= 24x24px` (`w-6 h-6` minimum) and functional UI text at `>= 11px` (`text-[11px]` floor).
- Non-default `@fontsource/*` packages are lazy-loaded in `useTheme.ts`; keep `main.ts` limited to default fonts.
- Respect `prefers-reduced-motion: reduce` for transitions, smooth scrolling, and loading spinners.
