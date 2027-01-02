<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue';

import { api, extractApiError } from '@/core/api';
import { confirmAction } from '@/core/confirmation';
import { useAuthStore } from '@/stores/auth';
import { useWarehouseAccessStore } from '@/modules/warehouse/access';
import AutomationRules from '@/modules/platform/components/AutomationRules.vue';
import {
   WAREHOUSE_AUTOMATION,
   TASK_AUTOMATION,
} from '@/modules/platform/automationDesigner';
import '@/scss/components/products.scss';

type EntitlementStatus =
   'granted' | 'revoked' | 'expired' | 'not_yet_valid' | 'not_granted';
type InstallationStatus =
   | 'installing'
   | 'installed'
   | 'active'
   | 'disabling'
   | 'disabled'
   | 'suspended';
type ProductAction = 'install' | 'upgrade' | 'activate' | 'disable';
type BadgeTone = 'ok' | 'info' | 'warning' | 'danger' | 'muted';

interface OrganizationProduct {
   product_code: string;
   name: string;
   description: string;
   version: string;
   product_type: string;
   entitlement_status: EntitlementStatus;
   installation_status: InstallationStatus | null;
   manifest_current: boolean;
   can_install: boolean;
   can_activate: boolean;
   blockers: string[];
   installed_at: string | null;
   activated_at: string | null;
   suspended_at: string | null;
   disabled_at: string | null;
}

const ENTITLEMENT_LABELS: Record<EntitlementStatus, string> = {
   granted: 'Право предоставлено',
   revoked: 'Право отозвано',
   expired: 'Срок права истёк',
   not_yet_valid: 'Право ещё не действует',
   not_granted: 'Право не предоставлено',
};

const ENTITLEMENT_TONES: Record<EntitlementStatus, BadgeTone> = {
   granted: 'ok',
   revoked: 'danger',
   expired: 'warning',
   not_yet_valid: 'warning',
   not_granted: 'muted',
};

const INSTALLATION_LABELS: Record<InstallationStatus, string> = {
   installing: 'Устанавливается',
   installed: 'Установлен',
   active: 'Активен',
   disabling: 'Отключается',
   disabled: 'Отключён',
   suspended: 'Приостановлен',
};

const INSTALLATION_TONES: Record<InstallationStatus, BadgeTone> = {
   installing: 'info',
   installed: 'info',
   active: 'ok',
   disabling: 'warning',
   disabled: 'muted',
   suspended: 'danger',
};

const ACTION_LABELS: Record<ProductAction, string> = {
   install: 'Установка',
   upgrade: 'Обновление схемы',
   activate: 'Активация',
   disable: 'Отключение',
};

const ACTION_ENDPOINTS: Record<ProductAction, string> = {
   install: 'install',
   upgrade: 'upgrade',
   activate: 'activate',
   disable: 'disable',
};

const POLL_INTERVAL_MS = 3000;

const authStore = useAuthStore();
const warehouseAccess = useWarehouseAccessStore();
const products = ref<OrganizationProduct[]>([]);
const loading = ref(false);
const busyKey = ref('');
const error = ref('');
const success = ref('');

let pollTimer: number | undefined;
let loadSequence = 0;

const canManage = computed(() => {
   const role = authStore.currentMembership?.role_code;
   return role === 'owner' || role === 'admin';
});

const hasPendingOperations = computed(() =>
   products.value.some((product) =>
      ['installing', 'disabling'].includes(product.installation_status ?? '')
   )
);

function stopPolling() {
   if (pollTimer === undefined) return;
   window.clearTimeout(pollTimer);
   pollTimer = undefined;
}

function schedulePolling() {
   stopPolling();
   if (!hasPendingOperations.value) return;
   pollTimer = window.setTimeout(() => {
      pollTimer = undefined;
      void loadProducts(true);
   }, POLL_INTERVAL_MS);
}

async function loadProducts(silent = false) {
   const request = ++loadSequence;
   if (!silent) loading.value = true;
   if (!silent) error.value = '';
   try {
      const { data } = await api.get<OrganizationProduct[]>(
         '/organizations/current/products'
      );
      if (request !== loadSequence) return;
      products.value = data;
      void warehouseAccess.load(true);
   } catch (e) {
      if (request === loadSequence && !silent) {
         error.value = extractApiError(e);
      }
   } finally {
      if (request === loadSequence) {
         if (!silent) loading.value = false;
         schedulePolling();
      }
   }
}

function entitlementLabel(product: OrganizationProduct) {
   return (
      ENTITLEMENT_LABELS[product.entitlement_status] ??
      product.entitlement_status
   );
}

function entitlementTone(product: OrganizationProduct) {
   return ENTITLEMENT_TONES[product.entitlement_status] ?? 'muted';
}

function installationLabel(product: OrganizationProduct) {
   if (!product.installation_status) return 'Не установлен';
   return (
      INSTALLATION_LABELS[product.installation_status] ??
      product.installation_status
   );
}

function installationTone(product: OrganizationProduct) {
   if (!product.installation_status) return 'muted';
   return INSTALLATION_TONES[product.installation_status] ?? 'muted';
}

function isInstalledStatus(product: OrganizationProduct) {
   return ['installed', 'active', 'disabled'].includes(
      product.installation_status ?? ''
   );
}

function canUpgrade(product: OrganizationProduct) {
   return (
      canManage.value &&
      product.entitlement_status === 'granted' &&
      isInstalledStatus(product) &&
      !product.manifest_current
   );
}

function canDisable(product: OrganizationProduct) {
   return (
      canManage.value &&
      ['active', 'installed', 'suspended'].includes(
         product.installation_status ?? ''
      )
   );
}

function productHint(product: OrganizationProduct) {
   if (product.entitlement_status !== 'granted') {
      return 'Право использования продукта не предоставлено. Подключение выполняет оператор платформы.';
   }
   if (product.installation_status === 'installing') {
      return 'Схема продукта устанавливается фоновой операцией. Список обновится автоматически.';
   }
   if (product.installation_status === 'disabling') {
      return 'Продукт отключается. Список обновится автоматически.';
   }
   if (product.installation_status === 'suspended') {
      return 'Продукт приостановлен платформенной политикой; активация организацией запрещена.';
   }
   if (product.installation_status === 'disabled') {
      return 'Продукт отключён. Данные организации сохранены и станут доступны после повторной активации.';
   }
   if (!product.manifest_current) {
      return 'Установленная версия контракта отличается от версии приложения. Требуется обновление схемы.';
   }
   return '';
}

function formatDate(value: string | null) {
   return value ? new Date(value).toLocaleString('ru-RU') : '—';
}

function applyProduct(updated: OrganizationProduct) {
   const index = products.value.findIndex(
      (item) => item.product_code === updated.product_code
   );
   if (index === -1) {
      products.value = [...products.value, updated];
      return;
   }
   products.value[index] = updated;
}

async function runAction(product: OrganizationProduct, action: ProductAction) {
   if (!canManage.value || busyKey.value) return;
   if (action === 'disable') {
      const confirmed = await confirmAction(
         `Отключить продукт «${product.name}»? Данные организации сохранятся, но продукт станет недоступен.`,
         { confirmLabel: 'Отключить', tone: 'danger' }
      );
      if (!confirmed) return;
   }

   error.value = '';
   success.value = '';
   busyKey.value = `${product.product_code}:${action}`;

   try {
      const { data } = await api.post<OrganizationProduct>(
         `/organizations/current/products/${product.product_code}/${ACTION_ENDPOINTS[action]}`
      );
      applyProduct(data);
      if (data.installation_status === 'installing') {
         success.value = `${ACTION_LABELS[action]}: запрос принят, схема продукта обновляется в фоне.`;
      } else {
         success.value = `${ACTION_LABELS[action]}: продукт «${data.name}» — ${installationLabel(data).toLowerCase()}.`;
      }
      await loadProducts(true);
   } catch (e) {
      error.value = extractApiError(e);
   } finally {
      busyKey.value = '';
   }
}

function disableProduct(product: OrganizationProduct) {
   void runAction(product, 'disable');
}

onMounted(() => void loadProducts());
onUnmounted(() => stopPolling());
</script>

<template>
   <section class="products" aria-labelledby="products-title">
      <header class="products__header">
         <div class="products__heading">
            <p class="products__eyebrow">CRYSTAL PLATFORM · PRODUCT REGISTRY</p>
            <h1 id="products-title" class="products__title">
               Инструменты организации
            </h1>
            <p class="products__description">
               Подключайте и отключайте продукты платформы. Отключение сохраняет
               данные организации.
            </p>
         </div>
         <button
            class="button button--primary products__refresh"
            type="button"
            :disabled="loading || busyKey !== ''"
            @click="loadProducts()"
         >
            <i class="pi pi-refresh" aria-hidden="true" />
            <span>Обновить</span>
         </button>
      </header>

      <p
         v-if="error"
         class="products__notice products__notice--error"
         role="alert"
      >
         {{ error }}
      </p>
      <p
         v-if="success"
         class="products__notice products__notice--success"
         role="status"
      >
         {{ success }}
      </p>

      <div v-if="loading && !products.length" class="products__state">
         Загрузка продуктов…
      </div>
      <div v-else-if="!products.length" class="products__state">
         Продукты не найдены.
      </div>
      <div
         v-else
         class="products__list"
         :class="{ 'products__list--loading': loading }"
         :aria-busy="loading"
      >
         <article
            v-for="product in products"
            :key="product.product_code"
            class="products__card"
         >
            <div class="products__card-top">
               <div class="products__card-heading">
                  <h2 class="products__name">{{ product.name }}</h2>
                  <div class="products__meta">
                     <code class="products__code">{{
                        product.product_code
                     }}</code>
                     <span class="products__version"
                        >Версия {{ product.version }}</span
                     >
                  </div>
               </div>
               <div class="products__badges">
                  <span
                     class="products__badge"
                     :class="`products__badge--${entitlementTone(product)}`"
                  >
                     {{ entitlementLabel(product) }}
                  </span>
                  <span
                     class="products__badge"
                     :class="`products__badge--${installationTone(product)}`"
                  >
                     {{ installationLabel(product) }}
                  </span>
               </div>
            </div>

            <p class="products__card-description">
               {{ product.description }}
            </p>

            <p v-if="productHint(product)" class="products__hint">
               {{ productHint(product) }}
            </p>

            <ul
               v-if="product.blockers.length"
               class="products__blockers"
               aria-label="Что мешает подключению"
            >
               <li
                  v-for="blocker in product.blockers"
                  :key="blocker"
                  class="products__blocker"
               >
                  {{ blocker }}
               </li>
            </ul>

            <dl
               v-if="
                  product.installed_at ||
                  product.activated_at ||
                  product.disabled_at
               "
               class="products__dates"
            >
               <div v-if="product.installed_at" class="products__date">
                  <dt>Установлен</dt>
                  <dd>{{ formatDate(product.installed_at) }}</dd>
               </div>
               <div v-if="product.activated_at" class="products__date">
                  <dt>Активирован</dt>
                  <dd>{{ formatDate(product.activated_at) }}</dd>
               </div>
               <div v-if="product.disabled_at" class="products__date">
                  <dt>Отключён</dt>
                  <dd>{{ formatDate(product.disabled_at) }}</dd>
               </div>
            </dl>

            <div
               v-if="
                  canManage &&
                  (product.can_install ||
                     canUpgrade(product) ||
                     product.can_activate ||
                     canDisable(product))
               "
               class="products__actions"
            >
               <button
                  v-if="product.can_install"
                  class="button button--primary"
                  type="button"
                  :disabled="busyKey !== ''"
                  @click="runAction(product, 'install')"
               >
                  <span>Установить</span>
               </button>
               <button
                  v-if="canUpgrade(product)"
                  class="button button--secondary"
                  type="button"
                  :disabled="busyKey !== ''"
                  @click="runAction(product, 'upgrade')"
               >
                  <span>Обновить схему</span>
               </button>
               <button
                  v-if="product.can_activate"
                  class="button button--primary"
                  type="button"
                  :disabled="busyKey !== ''"
                  @click="runAction(product, 'activate')"
               >
                  <span>Активировать</span>
               </button>
               <button
                  v-if="canDisable(product)"
                  class="button button--danger"
                  type="button"
                  :disabled="busyKey !== ''"
                  @click="disableProduct(product)"
               >
                  <span>Отключить</span>
               </button>
            </div>
         </article>
      </div>
      <AutomationRules v-if="canManage" :profile="TASK_AUTOMATION" />
      <AutomationRules v-if="canManage" :profile="WAREHOUSE_AUTOMATION" />
   </section>
</template>
