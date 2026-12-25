<script setup lang="ts">
import { nextTick, ref } from "vue";
import { ArrowDown, ArrowUp, ChevronDown, ChevronRight, ListChecks, Replace, ReplaceAll, X } from "lucide-vue-next";

const props = defineProps<{
  open: boolean;
  showReplace: boolean;
  query: string;
  replaceText: string;
  caseSensitive: boolean;
  wholeWord: boolean;
  regexp: boolean;
  matchCount: number;
  activeMatchIndex: number;
  regexError: boolean;
}>();

const emit = defineEmits<{
  (e: "update:query", value: string): void;
  (e: "update:replaceText", value: string): void;
  (e: "update:caseSensitive", value: boolean): void;
  (e: "update:wholeWord", value: boolean): void;
  (e: "update:regexp", value: boolean): void;
  (e: "update:showReplace", value: boolean): void;
  (e: "next"): void;
  (e: "prev"): void;
  (e: "selectAll"): void;
  (e: "replace"): void;
  (e: "replaceAll"): void;
  (e: "close"): void;
}>();

const findInputRef = ref<HTMLInputElement | null>(null);
const replaceInputRef = ref<HTMLInputElement | null>(null);

function focusFind() {
  findInputRef.value?.focus();
  findInputRef.value?.select();
}

function focusReplace() {
  replaceInputRef.value?.focus();
  replaceInputRef.value?.select();
}

function onFindKeydown(e: KeyboardEvent) {
  if (e.key === "Escape") {
    e.preventDefault();
    emit("close");
    return;
  }
  if (e.key === "Enter") {
    e.preventDefault();
    if (e.altKey) emit("selectAll");
    else if (e.shiftKey) emit("prev");
    else emit("next");
  }
}

function onReplaceKeydown(e: KeyboardEvent) {
  if (e.key === "Escape") {
    e.preventDefault();
    emit("close");
    return;
  }
  if (e.key === "Enter") {
    e.preventDefault();
    if ((e.ctrlKey || e.metaKey) && e.altKey) emit("replaceAll");
    else emit("replace");
  }
}

function onBarKeydown(e: KeyboardEvent) {
  if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey) {
    const k = e.key.toLowerCase();
    if (k === "r" || k === "h") {
      e.preventDefault();
      emit("update:showReplace", true);
      void nextTick(() => focusReplace());
    }
  }
}

defineExpose({ focusFind, focusReplace });
</script>

<template>
  <div
    v-if="open"
    role="search"
    aria-label="Find and replace"
    class="border-b dbn-border dbn-elevated px-2.5 py-1.5 text-xs space-y-1.5 flex-shrink-0"
    @keydown="onBarKeydown"
  >
    <!-- Find Row -->
    <div class="flex flex-wrap items-center gap-1.5">
      <button
        type="button"
        aria-label="Toggle replace"
        :aria-expanded="showReplace"
        title="Toggle Replace (Ctrl+H / Ctrl+R)"
        class="w-6 h-6 flex items-center justify-center rounded dbn-muted dbn-hover"
        @click="emit('update:showReplace', !showReplace)"
      >
        <ChevronDown v-if="showReplace" class="w-3.5 h-3.5" />
        <ChevronRight v-else class="w-3.5 h-3.5" />
      </button>

      <div
        class="flex items-center flex-1 min-w-[200px] max-w-md rounded border dbn-input px-1.5 focus-within:ring-1 focus-within:ring-[var(--dbn-accent)]"
        :class="regexError ? 'border-[var(--dbn-danger)]' : 'dbn-border'"
      >
        <input
          ref="findInputRef"
          type="text"
          aria-label="Find"
          placeholder="Find..."
          :value="query"
          class="flex-1 min-w-0 bg-transparent py-1 px-1 text-xs font-mono focus:outline-none"
          @input="emit('update:query', ($event.target as HTMLInputElement).value)"
          @keydown="onFindKeydown"
        />
        <div class="flex items-center gap-0.5 flex-shrink-0">
          <button
            type="button"
            aria-label="Match Case"
            :aria-pressed="caseSensitive"
            title="Match Case"
            class="w-6 h-6 flex items-center justify-center rounded text-[11px] font-mono border transition-colors"
            :class="caseSensitive ? 'dbn-accent-active font-semibold' : 'border-transparent dbn-muted dbn-hover'"
            @click="emit('update:caseSensitive', !caseSensitive)"
          >
            Aa
          </button>
          <button
            type="button"
            aria-label="Match Whole Word"
            :aria-pressed="wholeWord"
            title="Match Whole Word"
            class="w-6 h-6 flex items-center justify-center rounded text-[11px] font-mono border transition-colors"
            :class="wholeWord ? 'dbn-accent-active font-semibold' : 'border-transparent dbn-muted dbn-hover'"
            @click="emit('update:wholeWord', !wholeWord)"
          >
            W
          </button>
          <button
            type="button"
            aria-label="Use Regular Expression"
            :aria-pressed="regexp"
            title="Use Regular Expression"
            class="w-6 h-6 flex items-center justify-center rounded text-[11px] font-mono border transition-colors"
            :class="regexp ? 'dbn-accent-active font-semibold' : 'border-transparent dbn-muted dbn-hover'"
            @click="emit('update:regexp', !regexp)"
          >
            .*
          </button>
        </div>
      </div>

      <span class="text-[11px] tabular-nums min-w-[68px] text-center select-none" aria-live="polite">
        <span v-if="regexError" class="dbn-text-danger font-medium">Invalid regex</span>
        <span v-else-if="query && matchCount === 0" class="dbn-text-danger">No results</span>
        <span v-else-if="query && matchCount > 0" class="dbn-muted">
          {{ activeMatchIndex > 0 ? `${activeMatchIndex} of ${matchCount}` : `${matchCount} found` }}
        </span>
      </span>

      <div class="flex items-center gap-0.5">
        <button
          type="button"
          aria-label="Previous match"
          title="Previous match (Shift+Enter)"
          :disabled="matchCount === 0"
          class="w-6 h-6 flex items-center justify-center rounded dbn-muted dbn-hover disabled:opacity-35"
          @click="emit('prev')"
        >
          <ArrowUp class="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          aria-label="Next match"
          title="Next match (Enter)"
          :disabled="matchCount === 0"
          class="w-6 h-6 flex items-center justify-center rounded dbn-muted dbn-hover disabled:opacity-35"
          @click="emit('next')"
        >
          <ArrowDown class="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          aria-label="Select all matches"
          title="Select all matches (Alt+Enter)"
          :disabled="matchCount === 0"
          class="w-6 h-6 flex items-center justify-center rounded dbn-muted dbn-hover disabled:opacity-35"
          @click="emit('selectAll')"
        >
          <ListChecks class="w-3.5 h-3.5" />
        </button>
      </div>

      <button
        type="button"
        aria-label="Close find and replace"
        title="Close (Escape)"
        class="ml-auto w-6 h-6 flex items-center justify-center rounded dbn-muted dbn-hover hover:text-[var(--dbn-text)]"
        @click="emit('close')"
      >
        <X class="w-3.5 h-3.5" />
      </button>
    </div>

    <!-- Replace Row -->
    <div v-if="showReplace" class="flex flex-wrap items-center gap-1.5 pl-[30px]">
      <input
        ref="replaceInputRef"
        type="text"
        aria-label="Replace"
        placeholder="Replace..."
        :value="replaceText"
        class="flex-1 min-w-[200px] max-w-md rounded border dbn-border dbn-input px-2 py-1 text-xs font-mono focus:outline-none focus:ring-1 focus:ring-[var(--dbn-accent)]"
        @input="emit('update:replaceText', ($event.target as HTMLInputElement).value)"
        @keydown="onReplaceKeydown"
      />
      <button
        type="button"
        :disabled="matchCount === 0"
        title="Replace (Enter)"
        class="min-h-6 px-2.5 py-0.5 rounded border dbn-border dbn-panel dbn-hover text-[11px] font-medium inline-flex items-center gap-1 disabled:opacity-35"
        @click="emit('replace')"
      >
        <Replace class="w-3 h-3" />
        <span>Replace</span>
      </button>
      <button
        type="button"
        :disabled="matchCount === 0"
        title="Replace All (Ctrl+Alt+Enter)"
        class="min-h-6 px-2.5 py-0.5 rounded border dbn-border dbn-panel dbn-hover text-[11px] font-medium inline-flex items-center gap-1 disabled:opacity-35"
        @click="emit('replaceAll')"
      >
        <ReplaceAll class="w-3 h-3" />
        <span>Replace All</span>
      </button>
    </div>
  </div>
</template>
