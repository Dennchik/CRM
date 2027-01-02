<script setup lang="ts">
import '../../../scss/components/window-taskbar.scss';

interface TaskbarWindow {
   id: string;
   title: string;
}

defineProps<{ windows: TaskbarWindow[] }>();
const emit = defineEmits<{
   restore: [id: string];
   close: [id: string];
}>();
</script>

<template>
   <nav class="window-taskbar" aria-label="Панель задач">
      <span class="window-taskbar__brand" role="img" aria-label="CRYSTAL PLATFORM">
         <i class="icon icon-grid-black" aria-hidden="true"></i>
      </span>
      <span class="window-taskbar__divider" aria-hidden="true"></span>
      <div class="window-taskbar__windows">
         <div
            v-for="window in windows"
            :key="window.id"
            class="window-taskbar__window"
            :data-taskbar-window="window.id"
            @click="emit('restore', window.id)"
         >
            <span class="window-taskbar__title">{{ window.title }}</span>
            <div class="window-taskbar__actions">
               <button
                  :data-taskbar-restore="window.id"
                  type="button"
                  class="button window-taskbar__action"
                  :aria-label="`Развернуть ${window.title}`"
                  :title="`Развернуть ${window.title}`"
                  @click.stop="emit('restore', window.id)"
               >
                  <span aria-hidden="true"
                     ><i class="icon-external-link icon"></i
                  ></span>
               </button>
               <button
                  type="button"
                  class="button window-taskbar__action"
                  :aria-label="`Закрыть ${window.title}`"
                  :title="`Закрыть ${window.title}`"
                  @click.stop="emit('close', window.id)"
               >
                  <span aria-hidden="true"
                     ><i class="icon-close icon"></i
                  ></span>
               </button>
            </div>
         </div>
      </div>
   </nav>
</template>
