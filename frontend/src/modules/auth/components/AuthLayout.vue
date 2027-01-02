<script setup lang="ts">
defineProps<{ title: string }>();
</script>

<template>
   <section class="auth">
      <div class="auth__panel">
         <div class="auth__bg">
            <div class="mesh-bg">
               <span class="mesh-blob b1"></span>
               <span class="mesh-blob b2"></span>
               <span class="mesh-blob b3"></span>
            </div>
         </div>
         <div class="auth__content">
            <span class="auth__brand">
               <span class="auth__brand-mark">C</span>
               <span>CRYSTAL PLATFORM</span>
            </span>
            <h1 class="auth__title">{{ title }}</h1>
            <slot />
         </div>
      </div>
      <aside class="auth__welcome">
         <div class="auth__welcome-content">
            <span class="auth__welcome-eyebrow">Добро пожаловать в</span>
            <h2 class="auth__welcome-title">CRYSTAL PLATFORM</h2>
            <p class="auth__welcome-text">
               Универсальная CRM-платформа: клиентская база, сделки и задачи в
               одном рабочем пространстве вашей организации.
            </p>
         </div>
      </aside>
   </section>
</template>
