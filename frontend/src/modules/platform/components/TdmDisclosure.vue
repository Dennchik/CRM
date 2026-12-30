<script setup lang="ts">
import {
   onBeforeUnmount,
   onMounted,
   shallowRef,
   useId,
   useTemplateRef,
} from 'vue';
import Collapse from '@/assets/collapse';

defineProps<{ title: string }>();
const id = useId();
const panel = useTemplateRef<HTMLElement>('panel');
const expanded = shallowRef(false);
let collapse: Collapse | undefined;
onMounted(() => {
   if (panel.value) collapse = new Collapse(panel.value);
});
onBeforeUnmount(() => collapse?.destroy());
function toggle() {
   collapse?.toggle();
   expanded.value = collapse?.isOpen() ?? false;
}
</script>

<template>
   <div class="tdm-admin__disclosure">
      <button
         class="button tdm-admin__text-button"
         type="button"
         :aria-expanded="expanded"
         :aria-controls="id"
         @click="toggle"
      >
         <span>{{ title }}</span
         ><span aria-hidden="true">{{ expanded ? '−' : '+' }}</span>
      </button>
      <div :id="id" ref="panel" data-tdm-disclosure-panel hidden>
         <div class="tdm-admin__technical"><slot /></div>
      </div>
   </div>
</template>
