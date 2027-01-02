import {
   cloneConditions,
   type ConditionGroup,
} from '@/modules/platform/automationConditions';

export type AutomationLink = 'company' | 'contact' | 'deal' | 'lead';
export interface ConditionResult {
   kind: 'group' | 'title_contains' | 'has_link';
   matched: boolean;
   operator: 'and' | 'or' | null;
   value: string | null;
   items: ConditionResult[];
}
export interface ProcessDefinition {
   schema_version: 1 | 2;
   name: string;
   trigger: 'tasks.task.completed' | 'warehouse.document.changed';
   title_contains: string;
   required_link: 'any' | AutomationLink;
   conditions?: ConditionGroup | null;
   action:
      | 'crm.record_task_completion_activity'
      | 'crm.record_warehouse_document_activity';
   targets: AutomationLink[];
}
export interface DesignerState {
   draft_version: number;
   draft: ProcessDefinition;
   published: ProcessDefinition | null;
   published_revision: string | null;
}
export interface ProcessVersion {
   id: string;
   revision_id: string;
   actor_id: string;
   created_at: string;
   definition: ProcessDefinition;
}
export const AUTOMATION_LINKS: { value: AutomationLink; label: string }[] = [
   { value: 'company', label: 'Компании' },
   { value: 'contact', label: 'Контакты' },
   { value: 'deal', label: 'Сделки' },
   { value: 'lead', label: 'Лиды' },
];
export const defaultProcess = (): ProcessDefinition => ({
   schema_version: 1,
   name: 'Активность при завершении задачи',
   trigger: 'tasks.task.completed',
   title_contains: '',
   required_link: 'any',
   action: 'crm.record_task_completion_activity',
   targets: ['company', 'contact', 'deal', 'lead'],
});
export const cloneProcess = (value: ProcessDefinition): ProcessDefinition => ({
   ...value,
   targets: [...value.targets],
   ...(value.conditions !== undefined
      ? { conditions: cloneConditions(value.conditions) }
      : {}),
});

export interface AutomationProfile {
   key: 'tasks' | 'warehouse';
   path: string;
   title: string;
   description: string;
   toggleLabel: string;
   eventLabel: string;
   textLabel: string;
   sourceLabel: string;
   hint: string;
   links: typeof AUTOMATION_LINKS;
   definition: () => ProcessDefinition;
}
export const TASK_AUTOMATION: AutomationProfile = {
   key: 'tasks',
   path: '/organizations/current/automations/task-completion-activity',
   title: 'Завершение задачи → активность',
   description: 'Активность клиента при завершении связанной задачи.',
   toggleLabel: 'Добавлять активность при завершении связанной задачи',
   eventLabel: 'Задача завершена',
   textLabel: 'названия задачи',
   sourceLabel: 'задач',
   hint: 'Настройка действует только для новых завершений. Возврат задачи в работу и новое завершение создают новый факт. Повторы доставки не дублируют активность.',
   links: AUTOMATION_LINKS,
   definition: defaultProcess,
};
export const WAREHOUSE_AUTOMATION: AutomationProfile = {
   key: 'warehouse',
   path: '/organizations/current/automations/warehouse-document-activity',
   title: 'Склад → активность',
   description:
      'Активность каждой явно связанной компании или сделки при проведении и сторно документа.',
   toggleLabel:
      'Добавлять активность при проведении или сторно складского документа',
   eventLabel: 'Документ проведён или сторнирован',
   textLabel: 'номера документа',
   sourceLabel: 'склада',
   hint: 'Сохраняются прямые связи на момент операции. Позднее изменение связей не меняет событие; дополнительные связи по цепочке не вычисляются. Повтор доставки не создаёт дубликаты.',
   links: AUTOMATION_LINKS.filter((item) =>
      ['company', 'deal'].includes(item.value)
   ),
   definition: () => ({
      ...defaultProcess(),
      name: 'Склад — активность клиента',
      trigger: 'warehouse.document.changed',
      action: 'crm.record_warehouse_document_activity',
      targets: ['company', 'deal'],
   }),
};
