export interface TdmOrganization {
   tenant_id: string;
   organization_name: string;
   organization_slug: string;
   organization_active: boolean;
   placement_id: string | null;
   placement_status: string | null;
   database_name: string | null;
   cluster_id: string | null;
   cluster_code: string | null;
   cluster_active: boolean | null;
   updated_at: string | null;
}

export interface TdmOperation {
   id: string;
   tenant_id: string;
   organization_name: string | null;
   placement_id: string;
   operation_type: string;
   status: string;
   attempt_count: number;
   max_attempts: number;
   error_code: string | null;
   error_message: string | null;
   created_at: string;
   completed_at: string | null;
   correlation_id: string | null;
}

export const TDM_STATUS_LABELS: Record<string, string> = {
   queued: 'Ожидает запуска',
   running: 'Выполняется',
   retry: 'Ожидает повтора',
   succeeded: 'Завершено',
   failed: 'Требует внимания',
   cancelled: 'Отменено',
};
export const TDM_OPERATION_LABELS: Record<string, string> = {
   provision: 'Подготовка базы организации',
   migrate: 'Обновление структуры данных',
   validate: 'Проверка базы',
   backup: 'Создание резервной копии',
   restore: 'Восстановление из копии',
   move: 'Перенос на другой сервер',
   decommission: 'Удаление базы',
   deactivate_membership: 'Обработка отключения сотрудника',
};
const placementLabels: Record<string, string> = {
   ready: 'База подготовлена',
   provisioning: 'База создаётся',
   moving: 'Выполняется перенос',
   restoring: 'Выполняется восстановление',
   quarantined: 'Доступ к базе приостановлен',
   deleting: 'Выполняется удаление',
   failed: 'Подготовка или обслуживание завершились ошибкой',
};
export function placementLabel(value: string | null): string {
   return value
      ? (placementLabels[value] ?? 'Неизвестное состояние базы')
      : 'База ещё не назначена';
}
export function maintenanceAllowed(
   organization: TdmOrganization | null
): boolean {
   return (
      !!organization?.placement_id &&
      organization.placement_status === 'ready' &&
      organization.cluster_active === true
   );
}
export function operationExplanation(operation: TdmOperation): string {
   if (operation.status === 'queued')
      return 'Задание принято. Оно начнётся, когда его заберёт служба обслуживания.';
   if (operation.status === 'running')
      return 'Служба выполняет задание. Дождитесь результата и обновите историю.';
   if (operation.status === 'retry')
      return 'Назначен автоматический повтор. Создавать такое же задание заново не нужно.';
   if (operation.status === 'succeeded')
      return 'Задание успешно завершено. Время завершения указано ниже.';
   if (operation.status === 'cancelled') return 'Ожидавшее задание отменено.';
   if (operation.error_code === 'backup_storage_not_configured')
      return 'Не настроено хранилище резервных копий. Сначала настройте хранение копий.';
   if (operation.error_code === 'cluster_unavailable')
      return 'Серверная группа недоступна или отключена. Проверьте её настройки.';
   return 'Задание не завершилось успешно. Изучите технические сведения и устраните причину перед повтором.';
}
