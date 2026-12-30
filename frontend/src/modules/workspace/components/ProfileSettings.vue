<script setup lang="ts">
import {
   computed,
   nextTick,
   onMounted,
   onUnmounted,
   reactive,
   ref,
   watch,
} from 'vue';
import { extractApiError } from '@/core/api';
import { confirmAction } from '@/core/confirmation';
import CustomSelect from '@/core/CustomSelect.vue';
import AvatarUploadDialog from './AvatarUploadDialog.vue';
import { useUnsavedChanges } from '@/core/useUnsavedChanges';
import { type ProfileUpdate, ROLE_LABELS } from '@/modules/auth/types';
import { useAuthStore } from '@/stores/auth';
import '../../../scss/components/profile-settings.scss';

const { closeRequest = 0, minimized = false } = defineProps<{
   closeRequest?: number;
   minimized?: boolean;
}>();
const emit = defineEmits<{ close: []; minimize: [] }>();
const authStore = useAuthStore();
const closeButton = ref<HTMLButtonElement | null>(null);
const profilePosition = ref({ x: 0, y: 0 });
const avatarDialogOpen = ref(false);
let profileDrag: {
   pointerId: number;
   startX: number;
   startY: number;
   x: number;
   y: number;
   bounds: { minX: number; maxX: number; minY: number };
} | null = null;

function getProfileBounds() {
   const surface = document.querySelector<HTMLElement>(
      '[data-profile-surface]'
   );
   const tools = document.querySelector<HTMLElement>('[data-profile-tools]');
   const boundary = document.querySelector<HTMLElement>(
      '[data-profile-boundary]'
   );
   if (!surface || !tools || !boundary) return null;
   const rect = surface.getBoundingClientRect();
   const toolbar = tools.getBoundingClientRect();
   const topBoundary = boundary.getBoundingClientRect().top;
   const { x, y } = profilePosition.value;
   return {
      minX: x - Math.min(rect.left, toolbar.left),
      maxX:
         x +
         document.documentElement.clientWidth -
         Math.max(rect.right, toolbar.right),
      minY: y + topBoundary - Math.min(rect.top, toolbar.top),
   };
}

// По низу окно не ограничиваем: его можно перемещать ниже границы viewport.
function setProfilePosition(
   x: number,
   y: number,
   bounds: NonNullable<ReturnType<typeof getProfileBounds>>
) {
   profilePosition.value = {
      x: Math.max(bounds.minX, Math.min(x, bounds.maxX)),
      y: Math.max(bounds.minY, y),
   };
}

function startProfileDrag(event: PointerEvent) {
   if (event.button !== 0 || !event.isPrimary || profileDrag) return;
   const handle = event.currentTarget;
   const bounds = getProfileBounds();
   if (!(handle instanceof HTMLButtonElement) || !bounds) return;
   const { x, y } = profilePosition.value;
   event.preventDefault();
   handle.focus({ preventScroll: true });
   handle.setPointerCapture(event.pointerId);
   profileDrag = {
      pointerId: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      x,
      y,
      bounds,
   };
}

function moveProfileDrag(event: PointerEvent) {
   if (!profileDrag || profileDrag.pointerId !== event.pointerId) return;
   setProfilePosition(
      profileDrag.x + event.clientX - profileDrag.startX,
      profileDrag.y + event.clientY - profileDrag.startY,
      profileDrag.bounds
   );
}

function endProfileDrag(event: PointerEvent) {
   if (profileDrag?.pointerId === event.pointerId) profileDrag = null;
}

function moveProfileByKey(event: KeyboardEvent) {
   const step = event.shiftKey ? 40 : 10;
   let { x, y } = profilePosition.value;
   switch (event.key) {
      case 'ArrowLeft':
         x -= step;
         break;
      case 'ArrowRight':
         x += step;
         break;
      case 'ArrowUp':
         y -= step;
         break;
      case 'ArrowDown':
         y += step;
         break;
      default:
         return;
   }
   const bounds = getProfileBounds();
   if (!bounds) return;
   event.preventDefault();
   setProfilePosition(x, y, bounds);
}

function keepProfileInViewport() {
   profileDrag = null;
   void nextTick(() => {
      const bounds = getProfileBounds();
      if (bounds)
         setProfilePosition(
            profilePosition.value.x,
            profilePosition.value.y,
            bounds
         );
   });
}

const profileTabs = [
   'Задачи',
   'Календарь',
   'Диск',
   'Лента',
   'Мои документы',
   'Аналитика',
   'Эффективность',
   'Время',
   'Отчёты',
];
const editing = ref(false);
const saving = ref(false);
const profileError = ref('');
const editingTenant = ref<string | null>(null);
const draft = reactive<ProfileUpdate>({
   first_name: '',
   last_name: '',
   middle_name: '',
   job_title: '',
   department: '',
   gender: '',
   notification_language: '',
});
const genderOptions = computed(() => [
   { value: '', label: 'Не указан' },
   ...(draft.gender && !['Мужской', 'Женский'].includes(draft.gender)
      ? [
           {
              value: draft.gender,
              label: `${draft.gender} (ранее сохранено)`,
              disabled: true,
           },
        ]
      : []),
   { value: 'Мужской', label: 'Мужской' },
   { value: 'Женский', label: 'Женский' },
]);
const savedDraft = ref('');
const isDirty = computed(
   () => editing.value && JSON.stringify(draft) !== savedDraft.value
);
useUnsavedChanges(
   () => isDirty.value || saving.value,
   () => !minimized
);

function beginEdit() {
   const user = authStore.user;
   if (!user) return;
   Object.assign(draft, {
      first_name: user.first_name ?? user.full_name,
      last_name: user.last_name ?? '',
      middle_name: user.middle_name ?? '',
      job_title: authStore.currentMembership?.job_title ?? '',
      department: authStore.currentMembership?.department ?? '',
      gender: user.gender ?? '',
      notification_language: user.notification_language ?? '',
   });
   editingTenant.value = authStore.tenantId;
   savedDraft.value = JSON.stringify(draft);
   profileError.value = '';
   editing.value = true;
   void nextTick(() =>
      document
         .querySelector<HTMLInputElement>('[data-profile-first-name]')
         ?.focus()
   );
}

async function canDiscard() {
   return (
      !saving.value &&
      (!isDirty.value ||
         (await confirmAction(
            'Изменения не сохранены. Отменить редактирование?',
            {
               title: 'Несохранённые изменения',
               confirmLabel: 'Отменить редактирование',
            }
         )))
   );
}

async function cancelEdit() {
   if (!(await canDiscard())) return;
   editing.value = false;
   profileError.value = '';
   void nextTick(() =>
      document.querySelector<HTMLButtonElement>('[data-profile-edit]')?.focus()
   );
}

async function requestClose() {
   if (!(await canDiscard())) return;
   emit('close');
}

watch(
   () => closeRequest,
   () => {
      void requestClose();
   }
);

async function saveProfile() {
   if (saving.value) return;
   if (!editingTenant.value || editingTenant.value !== authStore.tenantId) {
      profileError.value =
         'Вернитесь в организацию, в которой начали редактирование.';
      return;
   }
   const values = Object.fromEntries(
      Object.entries(draft).map(([key, value]) => [key, value.trim()])
   ) as unknown as ProfileUpdate;
   if (!values.first_name) {
      profileError.value = 'Укажите имя.';
      return;
   }
   if (
      [values.first_name, values.last_name, values.middle_name]
         .filter(Boolean)
         .join(' ').length > 160
   ) {
      profileError.value =
         'Общая длина имени не должна превышать 160 символов.';
      return;
   }
   saving.value = true;
   profileError.value = '';
   try {
      await authStore.updateProfile(values, editingTenant.value);
      editing.value = false;
   } catch (error) {
      profileError.value = extractApiError(error);
   } finally {
      saving.value = false;
   }
}

const visibleTabCount = ref(0);
const moreOpen = ref(false);
const visibleTabs = computed(() => profileTabs.slice(0, visibleTabCount.value));
const overflowTabs = computed(() => [
   ...profileTabs.slice(visibleTabCount.value),
   'Проекты',
]);
let navObserver: ResizeObserver | undefined;

function updateProfileTabs() {
   const nav = document.querySelector<HTMLElement>('[data-profile-nav]');
   const measure = document.querySelector<HTMLElement>(
      '[data-profile-measure]'
   );
   if (!nav || !measure) return;
   const current = measure.querySelector<HTMLElement>(
      '[data-profile-measure-current]'
   );
   const more = measure.querySelector<HTMLElement>(
      '[data-profile-measure-more]'
   );
   const items = measure.querySelectorAll<HTMLElement>(
      '[data-profile-measure-item]'
   );
   if (!current || !more) return;
   const gap = Number.parseFloat(getComputedStyle(measure).columnGap) || 0;
   let used =
      current.getBoundingClientRect().width +
      more.getBoundingClientRect().width +
      gap;
   let count = 0;
   for (const item of items) {
      const next = item.getBoundingClientRect().width + gap;
      if (used + next > nav.clientWidth) break;
      used += next;
      count += 1;
   }
   visibleTabCount.value = count;
}

function closeMore(restoreFocus = false) {
   moreOpen.value = false;
   if (restoreFocus)
      document
         .querySelector<HTMLButtonElement>('[data-profile-more-trigger]')
         ?.focus();
}

function onProfilePointer(event: PointerEvent) {
   const area = document.querySelector<HTMLElement>('[data-profile-more]');
   if (
      moreOpen.value &&
      event.target instanceof Node &&
      !area?.contains(event.target)
   )
      closeMore();
}

const awards = [
   'pi-thumbs-up',
   'pi-gift',
   'pi-trophy',
   'pi-star',
   'pi-heart',
   'pi-flag',
   'pi-sun',
   'pi-check-circle',
];
const initials = computed(
   () =>
      authStore.user?.full_name
         .trim()
         .split(/\s+/)
         .slice(0, 2)
         .map((word) => Array.from(word)[0] ?? '')
         .join('')
         .toLocaleUpperCase() || 'П'
);
const roleLabel = computed(
   () => ROLE_LABELS[authStore.currentMembership?.role_code ?? ''] ?? 'Участник'
);

onMounted(() => {
   closeButton.value?.focus();
   document.addEventListener('pointerdown', onProfilePointer);
   window.addEventListener('resize', keepProfileInViewport);
   void nextTick(() => {
      const nav = document.querySelector<HTMLElement>('[data-profile-nav]');
      if (nav) {
         navObserver = new ResizeObserver(updateProfileTabs);
         navObserver.observe(nav);
      }
      updateProfileTabs();
      void document.fonts.ready.then(updateProfileTabs);
   });
});
onUnmounted(() => {
   navObserver?.disconnect();
   document.removeEventListener('pointerdown', onProfilePointer);
   window.removeEventListener('resize', keepProfileInViewport);
   profileDrag = null;
});
</script>

<template>
   <section
      data-profile-boundary
      class="profile-settings"
      role="region"
      aria-labelledby="profile-settings-title"
      @keydown.esc.stop="requestClose"
      @click.self="requestClose"
   >
      <div
         data-profile-surface
         class="profile-settings__surface"
         :style="{ translate: `${profilePosition.x}px ${profilePosition.y}px` }"
      >
         <div data-profile-tools class="profile-settings__tools">
            <button
               type="button"
               class="button profile-settings__tool profile-settings__drag-handle"
               aria-label="Переместить окно профиля"
               title="Перетащите окно или используйте клавиши со стрелками"
               @pointerdown="startProfileDrag"
               @pointermove="moveProfileDrag"
               @pointerup="endProfileDrag"
               @pointercancel="endProfileDrag"
               @lostpointercapture="endProfileDrag"
               @keydown="moveProfileByKey"
            >
               <i class="icon icon-ellipsis" aria-hidden="true"></i>
            </button>
            <button
               ref="closeButton"
               data-profile-close
               type="button"
               class="button profile-settings__tool"
               aria-label="Закрыть профиль"
               @click="requestClose"
            >
               <i class="icon-close icon" aria-hidden="true"></i>
            </button>
            <button
               type="button"
               class="button profile-settings__tool"
               aria-label="Ссылка на профиль — скоро"
               aria-disabled="true"
               title="Скоро"
            >
               <i class="icon-link-2 icon" aria-hidden="true"></i>
            </button>
            <button
               type="button"
               class="button profile-settings__tool"
               aria-label="Свернуть профиль"
               title="Свернуть профиль"
               @click="emit('minimize')"
            >
               <i class="icon-minus icon" aria-hidden="true"></i>
            </button>
            <button
               type="button"
               class="button profile-settings__tool"
               aria-label="Открыть отдельно — скоро"
               aria-disabled="true"
               title="Скоро"
            >
               <i class="icon-external-link icon" aria-hidden="true"></i>
            </button>
         </div>
         <div class="profile-settings__scroll">
            <header class="profile-settings__header">
               <div>
                  <h3 id="profile-settings-title">
                     {{ authStore.user?.full_name ?? 'Профиль' }}
                  </h3>
               </div>
               <div class="profile-settings__header-actions">
                  <button
                     class="button"
                     type="button"
                     aria-disabled="true"
                     title="Скоро"
                  >
                     <span class="link-underline-center">Расширения</span>
                  </button>
                  <button
                     class="button"
                     type="button"
                     aria-disabled="true"
                     title="Скоро"
                  >
                     <span class="link-underline-center">Безопасность</span>
                  </button>
               </div>
            </header>
            <nav
               data-profile-nav
               class="profile-settings__tabs"
               aria-label="Разделы профиля"
            >
               <span class="profile-settings__tab-current" aria-current="page"
                  >Профиль</span
               >
               <button
                  class="button button--secondary"
                  v-for="item in visibleTabs"
                  :key="item"
                  type="button"
                  aria-disabled="true"
                  :title="`${item} — скоро`"
               >
                  <span>{{ item }}</span>
               </button>
               <div
                  data-profile-more
                  class="profile-settings__more"
                  @keydown.esc.stop="closeMore(true)"
               >
                  <button
                     data-profile-more-trigger
                     type="button"
                     class="button profile-settings__more-trigger"
                     :aria-expanded="moreOpen"
                     :aria-controls="moreOpen ? 'profile-more-menu' : undefined"
                     @click="moreOpen = !moreOpen"
                  >
                     <span>Ещё</span>
                     <i class="pi pi-angle-down" aria-hidden="true"></i>
                  </button>
                  <Transition
                     enter-active-class="profile-settings__more-menu--enter-active"
                     enter-from-class="profile-settings__more-menu--enter-from"
                     leave-active-class="profile-settings__more-menu--leave-active"
                     leave-to-class="profile-settings__more-menu--leave-to"
                  >
                     <div
                        v-if="moreOpen"
                        id="profile-more-menu"
                        class="profile-settings__more-menu"
                     >
                        <button
                           class="button"
                           v-for="item in overflowTabs"
                           :key="item"
                           type="button"
                           aria-disabled="true"
                           :title="`${item} — скоро`"
                        >
                           <span>{{ item }}</span>
                        </button>
                        <p class="profile-settings__more-label">Управление</p>
                        <button
                           class="button"
                           type="button"
                           aria-disabled="true"
                           title="Скоро"
                        >
                           <i class="icon icon-settings-options"></i>
                           <span>Настроить меню</span>
                        </button>
                        <button
                           class="button"
                           type="button"
                           aria-disabled="true"
                           title="Скоро"
                        >
                           <span>Вернуть меню по умолчанию</span>
                        </button>
                     </div>
                  </Transition>
               </div>
               <div
                  data-profile-measure
                  class="profile-settings__measure"
                  aria-hidden="true"
                  inert
               >
                  <span
                     data-profile-measure-current
                     class="profile-settings__tab-current"
                     >Профиль</span
                  >
                  <button
                     class="button"
                     v-for="item in profileTabs"
                     :key="item"
                     data-profile-measure-item
                     type="button"
                  >
                     <span>{{ item }}</span>
                  </button>
                  <button
                     data-profile-measure-more
                     type="button"
                     class="button profile-settings__more-trigger"
                  >
                     <span>Ещё</span>
                     <i class="pi pi-angle-down" aria-hidden="true"></i>
                  </button>
               </div>
            </nav>

            <div v-if="authStore.user" class="profile-settings__layout">
               <div class="profile-settings__sidebar">
                  <div class="profile-settings__identity">
                     <div class="profile-settings__identity-meta">
                        <span>{{ roleLabel }}</span>
                        <span>{{
                           authStore.presence === 'online'
                              ? 'В сети'
                              : 'Статус недоступен'
                        }}</span>
                        <span class="profile-settings__identity-dot"></span>
                     </div>
                     <div class="profile-settings__avatar">
                        <button
                           data-avatar-open
                           type="button"
                           class="button profile-settings__avatar-circle"
                           aria-label="Загрузить фото профиля"
                           @click="avatarDialogOpen = true"
                        >
                           <span class="profile-settings__avatar-initials">
                              <img
                                 v-if="authStore.avatarUrl"
                                 :src="authStore.avatarUrl"
                                 alt=""
                              />
                              <template v-else>{{ initials }}</template>
                           </span>
                           <span class="profile-settings__avatar-back">
                              <i class="icon-download icon"></i>
                              <span>Загрузить фото</span>
                           </span>
                        </button>
                     </div>
                     <div class="profile-settings__identity-info">
                        <h2>{{ authStore.user.full_name }}</h2>
                        <p>{{ roleLabel }}</p>
                     </div>
                  </div>
                  <section
                     class="profile-settings__card profile-settings__devices"
                     aria-label="Приложения"
                  >
                     <button
                        class="button"
                        type="button"
                        aria-disabled="true"
                        title="Скоро"
                     >
                        <i class="pi pi-mobile" aria-hidden="true"></i>
                        <span>Для телефона</span>
                     </button>
                     <button
                        class="button"
                        type="button"
                        aria-disabled="true"
                        title="Скоро"
                     >
                        <i class="pi pi-desktop" aria-hidden="true"></i>
                        <span>Для компьютера</span>
                     </button>
                  </section>
                  <section class="profile-settings__card-awards">
                     <div class="profile-settings__awards-heading">
                        <h3>Благодарности</h3>
                     </div>
                     <div class="profile-settings__awards">
                        <button
                           class="button"
                           v-for="(icon, index) in awards"
                           :key="icon"
                           type="button"
                           aria-disabled="true"
                           :aria-label="`Благодарность ${index + 1} — скоро`"
                           title="Скоро"
                        >
                           <i :class="['pi', icon]" aria-hidden="true"></i>
                        </button>
                     </div>
                  </section>
               </div>

               <div class="profile-settings__details">
                  <section class="profile-settings__card">
                     <div class="profile-settings__card-heading">
                        <h2>Контактная информация</h2>
                        <button
                           class="button profile-settings__edit"
                           v-if="!editing"
                           data-profile-edit
                           type="button"
                           @click="beginEdit"
                        >
                           <span class="link-underline-center">Изменить</span>
                        </button>
                     </div>
                     <form
                        v-if="editing"
                        class="profile-settings__form"
                        @submit.prevent="saveProfile"
                     >
                        <p
                           v-if="profileError"
                           class="profile-settings__error"
                           role="alert"
                        >
                           {{ profileError }}
                        </p>
                        <label class="profile-settings__field">
                           <span>Имя *</span>
                           <input
                              data-profile-first-name
                              v-model="draft.first_name"
                              type="text"
                              autocomplete="given-name"
                              maxlength="160"
                              required
                              :disabled="saving"
                           />
                        </label>
                        <label class="profile-settings__field">
                           <span>Фамилия</span>
                           <input
                              v-model="draft.last_name"
                              type="text"
                              autocomplete="family-name"
                              maxlength="80"
                              :disabled="saving"
                           />
                        </label>
                        <label class="profile-settings__field">
                           <span>Отчество</span>
                           <input
                              v-model="draft.middle_name"
                              type="text"
                              autocomplete="additional-name"
                              maxlength="80"
                              :disabled="saving"
                           />
                        </label>
                        <label class="profile-settings__field">
                           <span>Должность</span>
                           <input
                              v-model="draft.job_title"
                              type="text"
                              autocomplete="organization-title"
                              maxlength="160"
                              :disabled="saving"
                           />
                        </label>
                        <label class="profile-settings__field">
                           <span>Отдел</span>
                           <input
                              v-model="draft.department"
                              type="text"
                              maxlength="160"
                              :disabled="saving"
                           />
                        </label>
                        <label class="profile-settings__field">
                           <span>Пол</span>
                           <CustomSelect
                              v-model="draft.gender"
                              :options="genderOptions"
                              accessible-label="Пол"
                              :disabled="saving"
                              fluid
                           />
                        </label>
                        <label class="profile-settings__field">
                           <span>Язык уведомлений</span>
                           <input
                              v-model="draft.notification_language"
                              type="text"
                              maxlength="80"
                              :disabled="saving"
                           />
                        </label>
                        <div class="profile-settings__form-actions">
                           <button
                              class="button button--primary"
                              type="submit"
                              :disabled="saving"
                              :aria-busy="saving"
                           >
                              <span>{{
                                 saving ? 'Сохранение…' : 'Сохранить'
                              }}</span>
                           </button>
                           <button
                              class="button button--primary"
                              type="button"
                              :disabled="saving"
                              @click="cancelEdit"
                           >
                              <span>Отмена</span>
                           </button>
                        </div>
                     </form>
                     <dl v-else>
                        <div>
                           <dt>Имя</dt>
                           <dd>
                              {{
                                 authStore.user.first_name ??
                                 authStore.user.full_name
                              }}
                           </dd>
                        </div>
                        <div>
                           <dt>Электронная почта</dt>
                           <dd>{{ authStore.user.email }}</dd>
                        </div>
                        <div>
                           <dt>Фамилия</dt>
                           <dd>
                              {{ authStore.user.last_name || 'Не указана' }}
                           </dd>
                        </div>
                        <div>
                           <dt>Должность</dt>
                           <dd>
                              {{
                                 authStore.currentMembership?.job_title ||
                                 'Не указана'
                              }}
                           </dd>
                        </div>
                        <div>
                           <dt>Отдел</dt>
                           <dd>
                              {{
                                 authStore.currentMembership?.department ||
                                 'Не указан'
                              }}
                           </dd>
                        </div>
                        <div>
                           <dt>Отчество</dt>
                           <dd>
                              {{ authStore.user.middle_name || 'Не указано' }}
                           </dd>
                        </div>
                        <div>
                           <dt>Пол</dt>
                           <dd>{{ authStore.user.gender || 'Не указан' }}</dd>
                        </div>
                        <div>
                           <dt>Язык уведомлений</dt>
                           <dd>
                              {{
                                 authStore.user.notification_language ||
                                 'Не указан'
                              }}
                           </dd>
                        </div>
                     </dl>
                  </section>
                  <section class="profile-settings__card">
                     <div class="profile-settings__card-heading">
                        <h2>Регистрационные данные</h2>
                     </div>
                     <dl>
                        <div>
                           <dt>Вход по e-mail</dt>
                           <dd>{{ authStore.user.email }}</dd>
                        </div>
                        <div>
                           <dt>Телефон</dt>
                           <dd>Пока недоступно</dd>
                        </div>
                     </dl>
                  </section>
                  <section class="profile-settings__card">
                     <div class="profile-settings__card-heading">
                        <h2>Организация</h2>
                     </div>
                     <dl>
                        <div>
                           <dt>Название</dt>
                           <dd>
                              {{
                                 authStore.currentMembership
                                    ?.organization_name ?? 'Не выбрана'
                              }}
                           </dd>
                        </div>
                        <div>
                           <dt>Роль</dt>
                           <dd>{{ roleLabel }}</dd>
                        </div>
                     </dl>
                  </section>
                  <section class="profile-settings__card">
                     <div class="profile-settings__card-heading">
                        <h2>Информация для документов</h2>
                     </div>
                     <p>Раздел появится позже.</p>
                  </section>
                  <section class="profile-settings__card">
                     <div class="profile-settings__card-heading">
                        <h2>Обо мне</h2>
                     </div>
                     <p>Раздел появится позже.</p>
                  </section>
                  <section class="profile-settings__card">
                     <div class="profile-settings__card-heading">
                        <h2>Мои интересы</h2>
                     </div>
                     <p>Раздел появится позже.</p>
                  </section>
               </div>
            </div>
         </div>
      </div>
      <Transition
         enter-active-class="avatar-upload-dialog--enter-active"
         enter-from-class="avatar-upload-dialog--enter-from"
         leave-active-class="avatar-upload-dialog--leave-active"
         leave-to-class="avatar-upload-dialog--leave-to"
      >
         <AvatarUploadDialog
            v-if="avatarDialogOpen"
            @close="avatarDialogOpen = false"
         />
      </Transition>
   </section>
</template>

<!-- <style lang="scss" scoped src="./profile-settings.scss"></style> -->
