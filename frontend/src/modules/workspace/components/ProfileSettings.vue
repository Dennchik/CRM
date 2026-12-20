<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue';
import { ROLE_LABELS } from '@/modules/auth/types';
import { useAuthStore } from '@/stores/auth';
import '../../../scss/components/profile-settings.scss';

const emit = defineEmits<{ close: [] }>();
const authStore = useAuthStore();
const closeButton = ref<HTMLButtonElement | null>(null);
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
const visibleTabCount = ref(0);
const moreOpen = ref(false);
const visibleTabs = computed(() => profileTabs.slice(0, visibleTabCount.value));
const overflowTabs = computed(() => [...profileTabs.slice(visibleTabCount.value), 'Проекты']);
let navObserver: ResizeObserver | undefined;

function updateProfileTabs() {
   const nav = document.querySelector<HTMLElement>('[data-profile-nav]');
   const measure = document.querySelector<HTMLElement>('[data-profile-measure]');
   if (!nav || !measure) return;
   const current = measure.querySelector<HTMLElement>('[data-profile-measure-current]');
   const more = measure.querySelector<HTMLElement>('[data-profile-measure-more]');
   const items = measure.querySelectorAll<HTMLElement>('[data-profile-measure-item]');
   if (!current || !more) return;
   const gap = Number.parseFloat(getComputedStyle(measure).columnGap) || 0;
   let used = current.getBoundingClientRect().width + more.getBoundingClientRect().width + gap;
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
   if (restoreFocus) document.querySelector<HTMLButtonElement>('[data-profile-more-trigger]')?.focus();
}

function onProfilePointer(event: PointerEvent) {
   const area = document.querySelector<HTMLElement>('[data-profile-more]');
   if (moreOpen.value && event.target instanceof Node && !area?.contains(event.target)) closeMore();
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
});
</script>

<template>
   <section
      class="profile-settings"
      role="region"
      aria-labelledby="profile-settings-title"
      @keydown.esc.stop="emit('close')"
      @click.self="emit('close')"
   >
      <div class="profile-settings__surface">
         <div class="profile-settings__tools">
            <button
               ref="closeButton"
               type="button"
               class="profile-settings__tool"
               aria-label="Закрыть профиль"
               @click="emit('close')"
            >
               <i class="pi pi-times" aria-hidden="true"></i>
            </button>
            <button
               type="button"
               class="profile-settings__tool"
               aria-label="Ссылка на профиль — скоро"
               aria-disabled="true"
               title="Скоро"
            >
               <i class="pi pi-link" aria-hidden="true"></i>
            </button>
            <button
               type="button"
               class="profile-settings__tool"
               aria-label="Скачать — скоро"
               aria-disabled="true"
               title="Скоро"
            >
               <i class="pi pi-download" aria-hidden="true"></i>
            </button>
            <button
               type="button"
               class="profile-settings__tool"
               aria-label="Открыть отдельно — скоро"
               aria-disabled="true"
               title="Скоро"
            >
               <i class="pi pi-external-link" aria-hidden="true"></i>
            </button>
         </div>
         <div class="profile-settings__scroll">
            <header class="profile-settings__header">
               <div>
                  <h1 id="profile-settings-title">
                     {{ authStore.user?.full_name ?? 'Профиль' }}
                  </h1>
               </div>
               <div class="profile-settings__header-actions">
                  <button type="button" aria-disabled="true" title="Скоро">
                     Расширения
                  </button>
                  <button type="button" aria-disabled="true" title="Скоро">
                     Безопасность
                  </button>
               </div>
            </header>
            <nav data-profile-nav class="profile-settings__tabs" aria-label="Разделы профиля">
               <span class="profile-settings__tab-current" aria-current="page"
                  >Профиль</span
               >
               <button
                  v-for="item in visibleTabs"
                  :key="item"
                  type="button"
                  aria-disabled="true"
                  :title="`${item} — скоро`"
               >
                  {{ item }}
               </button>
               <div data-profile-more class="profile-settings__more" @keydown.esc.stop="closeMore(true)">
                  <button data-profile-more-trigger type="button" class="profile-settings__more-trigger" :aria-expanded="moreOpen" :aria-controls="moreOpen ? 'profile-more-menu' : undefined" @click="moreOpen = !moreOpen">Ещё <i class="pi pi-angle-down" aria-hidden="true"></i></button>
                  <div v-if="moreOpen" id="profile-more-menu" class="profile-settings__more-menu">
                     <button v-for="item in overflowTabs" :key="item" type="button" aria-disabled="true" :title="`${item} — скоро`">{{ item }}</button>
                     <p class="profile-settings__more-label">Управление</p>
                     <button type="button" aria-disabled="true" title="Скоро">Настроить меню</button>
                     <button type="button" aria-disabled="true" title="Скоро">Вернуть меню по умолчанию</button>
                  </div>
               </div>
               <div data-profile-measure class="profile-settings__measure" aria-hidden="true" inert>
                  <span data-profile-measure-current class="profile-settings__tab-current">Профиль</span>
                  <button v-for="item in profileTabs" :key="item" data-profile-measure-item type="button">{{ item }}</button>
                  <button data-profile-measure-more type="button" class="profile-settings__more-trigger">Ещё <i class="pi pi-angle-down" aria-hidden="true"></i></button>
               </div>
            </nav>

            <div v-if="authStore.user" class="profile-settings__layout">
               <div class="profile-settings__sidebar">
                  <div class="profile-settings__identity">
                     <div class="profile-settings__identity-meta">
                        <span>{{ roleLabel }}</span><span
                           >Статус недоступен</span
                        >
                     </div>
                     <span
                        class="profile-settings__avatar"
                        aria-hidden="true"
                        >{{ initials }}</span
                     >
                     <h2>{{ authStore.user.full_name }}</h2>
                     <p>{{ roleLabel }}</p>
                  </div>
                  <section
                     class="profile-settings__card profile-settings__devices"
                     aria-label="Приложения"
                  >
                     <button type="button" aria-disabled="true" title="Скоро">
                        <i class="pi pi-mobile" aria-hidden="true"></i> Для
                        телефона
                     </button>
                     <button type="button" aria-disabled="true" title="Скоро">
                        <i class="pi pi-desktop" aria-hidden="true"></i> Для
                        компьютера
                     </button>
                  </section>
                  <section class="profile-settings__card">
                     <h2>Благодарности</h2>
                     <div class="profile-settings__awards">
                        <button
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
                           type="button"
                           aria-disabled="true"
                           title="Скоро"
                        >
                           Изменить
                        </button>
                     </div>
                     <dl>
                        <div>
                           <dt>Имя</dt>
                           <dd>{{ authStore.user.full_name }}</dd>
                        </div>
                        <div>
                           <dt>Электронная почта</dt>
                           <dd>{{ authStore.user.email }}</dd>
                        </div>
                        <div>
                           <dt>Фамилия</dt>
                           <dd>Пока недоступно</dd>
                        </div>
                        <div>
                           <dt>Должность</dt>
                           <dd>Пока недоступно</dd>
                        </div>
                        <div>
                           <dt>Отдел</dt>
                           <dd>Пока недоступно</dd>
                        </div>
                        <div>
                           <dt>Отчество</dt>
                           <dd>Пока недоступно</dd>
                        </div>
                        <div>
                           <dt>Пол</dt>
                           <dd>Пока недоступно</dd>
                        </div>
                        <div>
                           <dt>Язык уведомлений</dt>
                           <dd>Пока недоступно</dd>
                        </div>
                     </dl>
                  </section>
                  <section class="profile-settings__card">
                     <h2>Регистрационные данные</h2>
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
                     <h2>Организация</h2>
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
                     <h2>Информация для документов</h2>
                     <p>Раздел появится позже.</p>
                  </section>
                  <section class="profile-settings__card">
                     <h2>Обо мне</h2>
                     <p>Раздел появится позже.</p>
                  </section>
                  <section class="profile-settings__card">
                     <h2>Мои интересы</h2>
                     <p>Раздел появится позже.</p>
                  </section>
               </div>
            </div>
         </div>
      </div>
   </section>
</template>

<!-- <style lang="scss" scoped src="./profile-settings.scss"></style> -->
