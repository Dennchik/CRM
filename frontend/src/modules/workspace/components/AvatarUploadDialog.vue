<script setup lang="ts">
import { nextTick, onMounted, onUnmounted, ref } from 'vue';
import { extractApiError } from '@/core/api';
import { useAuthStore } from '@/stores/auth';
import '../../../scss/components/avatar-upload-dialog.scss';

const emit = defineEmits<{ close: [] }>();
const authStore = useAuthStore();
const sourceUrl = ref<string | null>(null);
const zoom = ref(1);
const offset = ref({ x: 0, y: 0 });
const error = ref('');
const saving = ref(false);
const dragging = ref(false);
let sourceImage: ImageBitmap | null = null;
let dragStart: {
   x: number;
   y: number;
   offsetX: number;
   offsetY: number;
} | null = null;

function renderPreview() {
   const canvas = document.querySelector<HTMLCanvasElement>(
      '[data-avatar-preview]'
   );
   const context = canvas?.getContext('2d');
   if (!canvas || !context || !sourceImage) return;
   const size = canvas.width;
   const scale =
      Math.max(size / sourceImage.width, size / sourceImage.height) *
      zoom.value;
   const width = sourceImage.width * scale;
   const height = sourceImage.height * scale;
   offset.value.x = Math.max(
      (size - width) / 2,
      Math.min(offset.value.x, (width - size) / 2)
   );
   offset.value.y = Math.max(
      (size - height) / 2,
      Math.min(offset.value.y, (height - size) / 2)
   );
   context.clearRect(0, 0, size, size);
   context.drawImage(
      sourceImage,
      (size - width) / 2 + offset.value.x,
      (size - height) / 2 + offset.value.y,
      width,
      height
   );
}

async function selectFile(file?: File) {
   if (!file) return;
   if (file.size > 10 * 1024 * 1024) {
      error.value = 'Размер изображения должен быть не больше 10 МБ.';
      return;
   }
   try {
      const image = await createImageBitmap(file);
      sourceImage?.close();
      sourceImage = image;
      if (sourceUrl.value) URL.revokeObjectURL(sourceUrl.value);
      sourceUrl.value = URL.createObjectURL(file);
      zoom.value = 1;
      offset.value = { x: 0, y: 0 };
      error.value = '';
      await nextTick();
      renderPreview();
   } catch {
      error.value = 'Выберите изображение JPEG, PNG или WebP.';
   }
}

function onFileChange(event: Event) {
   const input = event.target as HTMLInputElement;
   void selectFile(input.files?.[0]);
   input.value = '';
}

function openPicker() {
   document.querySelector<HTMLInputElement>('[data-avatar-file]')?.click();
}

function close() {
   if (!saving.value) emit('close');
}

function handleKeydown(event: KeyboardEvent) {
   if (event.key === 'Escape') {
      event.stopPropagation();
      close();
   }
   if (event.key !== 'Tab') return;
   const controls = Array.from(
      document.querySelectorAll<HTMLElement>('[data-avatar-control]')
   ).filter(
      (element) => !(element instanceof HTMLButtonElement && element.disabled)
   );
   const first = controls[0];
   const last = controls[controls.length - 1];
   if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last?.focus();
   } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first?.focus();
   }
}

function onDrop(event: DragEvent) {
   event.preventDefault();
   dragging.value = false;
   void selectFile(event.dataTransfer?.files[0]);
}

function startDrag(event: PointerEvent) {
   if (!sourceImage) return;
   const canvas = event.currentTarget as HTMLCanvasElement;
   canvas.setPointerCapture(event.pointerId);
   dragStart = {
      x: event.clientX,
      y: event.clientY,
      offsetX: offset.value.x,
      offsetY: offset.value.y,
   };
}

function moveDrag(event: PointerEvent) {
   if (!dragStart) return;
   const canvas = event.currentTarget as HTMLCanvasElement;
   const factor = canvas.width / canvas.getBoundingClientRect().width;
   offset.value = {
      x: dragStart.offsetX + (event.clientX - dragStart.x) * factor,
      y: dragStart.offsetY + (event.clientY - dragStart.y) * factor,
   };
   renderPreview();
}

function endDrag() {
   dragStart = null;
}

async function save() {
   const canvas = document.querySelector<HTMLCanvasElement>(
      '[data-avatar-preview]'
   );
   if (!canvas || !sourceImage || saving.value) return;
   saving.value = true;
   error.value = '';
   try {
      const image = await new Promise<Blob>((resolve, reject) =>
         canvas.toBlob(
            (blob) =>
               blob
                  ? resolve(blob)
                  : reject(new Error('Не удалось подготовить фото.')),
            'image/jpeg',
            0.88
         )
      );
      await authStore.updateAvatar(image);
      close();
   } catch (reason) {
      error.value = extractApiError(reason);
   } finally {
      saving.value = false;
   }
}

onMounted(() =>
   document.querySelector<HTMLButtonElement>('[data-avatar-close]')?.focus()
);
onUnmounted(() => {
   if (sourceUrl.value) URL.revokeObjectURL(sourceUrl.value);
   sourceImage?.close();
   document.querySelector<HTMLButtonElement>('[data-avatar-open]')?.focus();
});
</script>

<template>
   <div class="avatar-upload-dialog" @keydown="handleKeydown">
      <section
         class="avatar-upload-dialog__panel"
         role="dialog"
         aria-modal="true"
         aria-labelledby="avatar-upload-title"
      >
         <div class="avatar-upload-dialog__header">
            <h2 id="avatar-upload-title">Загрузка файла</h2>
            <button
               data-avatar-control
               data-avatar-close
               type="button"
               class="button avatar-upload-dialog__close"
               aria-label="Закрыть загрузку фото"
               :disabled="saving"
               @click="close"
            >
               <span aria-hidden="true">
                  <i class="icon-close icon"></i>
               </span>
            </button>
         </div>
         <div
            class="avatar-upload-dialog__content"
            :class="{ 'avatar-upload-dialog__content--dragging': dragging }"
            @dragenter.prevent="dragging = true"
            @dragover.prevent
            @dragleave.prevent="dragging = false"
            @drop="onDrop"
         >
            <div class="avatar-upload-dialog__content-inner">
               <i class="icon-download icon"></i>
               <div class="avatar-upload-dialog__source">
                  <img
                     v-if="sourceUrl"
                     :src="sourceUrl"
                     alt="Выбранная фотография"
                  />
                  <p v-else>Перетащите фотографию сюда или выберите файл</p>
                  <button
                     data-avatar-control
                     type="button"
                     class="button button--primary"
                     :disabled="saving"
                     @click="openPicker"
                  >
                     <span>Выбрать фото</span>
                  </button>
                  <input
                     data-avatar-file
                     class="avatar-upload-dialog__file"
                     type="file"
                     accept="image/jpeg,image/png,image/webp"
                     @change="onFileChange"
                  />
               </div>
            </div>
            <span class="avatar-upload-dialog__arrow" aria-hidden="true"
               >→</span
            >
            <div class="avatar-upload-dialog__result">
               <canvas
                  data-avatar-preview
                  width="240"
                  height="240"
                  aria-label="Предпросмотр круглого аватара"
                  @pointerdown="startDrag"
                  @pointermove="moveDrag"
                  @pointerup="endDrag"
                  @pointercancel="endDrag"
               />
               <label v-if="sourceImage" class="avatar-upload-dialog__zoom"
                  >Масштаб
                  <input
                     data-avatar-control
                     v-model.number="zoom"
                     type="range"
                     min="1"
                     max="3"
                     step="0.1"
                     @input="renderPreview"
               /></label>
            </div>
         </div>
         <p v-if="error" class="avatar-upload-dialog__error" role="alert">
            {{ error }}
         </p>
         <div class="avatar-upload-dialog__actions">
            <button
               data-avatar-control
               type="button"
               class="button button--primary"
               :disabled="!sourceUrl || saving"
               @click="save"
            >
               <span>{{ saving ? 'Сохранение…' : 'Сохранить' }}</span>
            </button>
            <button
               data-avatar-control
               type="button"
               class="button button--secondary"
               :disabled="saving"
               @click="close"
            >
               <span>Отменить</span>
            </button>
         </div>
      </section>
   </div>
</template>
