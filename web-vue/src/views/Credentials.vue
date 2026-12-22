<template>
  <div
    class="credentials-page relative"
    :class="{ 'lg:flex lg:min-h-0 lg:flex-1 lg:flex-col': isWorkspaceLayout }"
  >
    <PagePanel
      class="flex flex-col gap-5"
      :class="{ 'min-h-0 flex-1': isWorkspaceLayout }"
    >
      <div class="flex flex-col gap-3">
        <div class="flex flex-wrap items-start justify-between gap-3">
          <FilterToolbar class="min-w-0 flex-1" :bordered="false" gap="tight">
            <Input
              :model-value="keyword"
              type="text"
              placeholder="搜索邮箱 / 账号 ID / 备注 / 状态"
              block
              root-class="min-w-[14rem] flex-1 md:max-w-sm"
              @update:model-value="keyword = $event"
            />
            <GroupedSelectMenu
              v-model="poolStatusFilter"
              :options="poolStatusOptions"
              placeholder="号池状态"
              selected-indicator="none"
              aria-label="号池状态筛选"
            />
            <GroupedSelectMenu
              v-model="statusFilter"
              :options="statusOptions"
              placeholder="账号状态"
              selected-indicator="none"
              aria-label="账号状态筛选"
            />
            <GroupedSelectMenu
              v-model="expiryOption"
              :options="expiryOptions"
              placeholder="AT 到期筛选"
              selected-indicator="none"
              aria-label="AT 到期筛选"
            />
            <template v-if="expiryOption === 'custom'">
              <Input
                :model-value="customExpiryValue"
                type="number"
                placeholder="数值"
                root-class="w-24"
                aria-label="自定义到期时间数值"
                @update:model-value="customExpiryValue = $event"
              />
              <GroupedSelectMenu
                v-model="customExpiryUnit"
                :options="customExpiryUnitOptions"
                selected-indicator="none"
                aria-label="自定义到期时间单位"
              />
            </template>
          </FilterToolbar>

          <FilterToolbar :bordered="false" gap="tight">
            <Button size="sm" variant="primary" :disabled="saving" @click="openCreateModal">
              新增凭据
            </Button>
            <Button size="sm" variant="outline" :disabled="importing" @click="openImportModal">
              导入
            </Button>
            <FloatingActionMenu
              label="刷新AT"
              :items="refreshMenuItems"
              :disabled="refreshBusy || loading"
              align="left"
              @select="handleRefreshAction"
            />
            <Button size="sm" variant="outline" :disabled="refreshBusy" @click="openRefreshSettingsModal">
              自动刷新设置
            </Button>
            <FloatingActionMenu
              label="导出"
              :items="exportMenuItems"
              :disabled="exportBusy || loading"
              align="left"
              @select="handleExportAction"
            />
            <FloatingActionMenu
              label="删除"
              :items="deleteMenuItems"
              :disabled="deleteBusy || selectedCount === 0"
              align="left"
              @select="handleDeleteAction"
            />
            <Button size="sm" variant="outline" :disabled="loading" @click="loadData()">
              刷新列表
            </Button>
          </FilterToolbar>
        </div>

        <div class="flex flex-wrap items-center gap-2">
          <StateBadge tone="muted" size="xs">全部 {{ summary.total }}</StateBadge>
          <StateBadge tone="success" size="xs">已入池 {{ summary.in_pool }}</StateBadge>
          <StateBadge tone="muted" size="xs">未入池 {{ summary.not_in_pool }}</StateBadge>
          <StateBadge tone="success" size="xs">正常 {{ summary.normal }}</StateBadge>
          <StateBadge tone="warning" size="xs">限流 {{ summary.limited }}</StateBadge>
          <StateBadge tone="danger" size="xs">异常 {{ summary.abnormal }}</StateBadge>
          <StateBadge tone="muted" size="xs">禁用 {{ summary.disabled }}</StateBadge>
          <StateBadge tone="danger" size="xs">已过期 {{ summary.expired }}</StateBadge>
          <StateBadge tone="warning" size="xs">24 小时内到期 {{ summary.expiring }}</StateBadge>
          <span class="text-xs text-muted-foreground">已勾选 {{ selectedCount }} 条</span>
        </div>
      </div>

      <TableShell
        :scroll-mode="isWorkspaceLayout ? 'contained' : 'page'"
        :scroll-class="isWorkspaceLayout ? 'max-h-[min(36rem,60dvh)] lg:max-h-none' : ''"
        sticky-header
        unframed
        :loading="loading && records.length === 0"
        loading-title="正在加载凭据"
        loading-description="读取凭据列表和关联账号状态。"
        :show-empty="!loading && records.length === 0"
        :empty-colspan="7"
        table-class="min-w-[960px] w-full"
        head-class="tracking-[0.16em]"
      >
        <template #head>
          <tr>
            <th class="w-12 py-2.5 pr-4">
              <Checkbox
                :model-value="allVisibleSelected"
                :indeterminate="someVisibleSelected"
                @update:model-value="toggleSelectAllVisible(Boolean($event))"
              >
                <span class="sr-only">全选当前页凭据</span>
              </Checkbox>
            </th>
            <th class="py-2.5 pr-5">邮箱 / 账号 ID</th>
            <th class="py-2.5 pr-5">密码</th>
            <th class="py-2.5 pr-5">2FA</th>
            <th class="py-2.5 pr-5 whitespace-nowrap">号池 / 账号状态</th>
            <th class="py-2.5 pr-5 whitespace-nowrap">AT / RT 到期时间</th>
            <th class="py-2.5 pr-3 text-right">操作</th>
          </tr>
        </template>
        <template #empty>
          <EmptyState
            plain
            title="暂无凭据数据"
            description="可以手动新增凭据，也可以导入 11.txt / 12.txt（邮箱----密码----2FA）或完整版 .jsonl 文件。"
          />
        </template>

        <tr
          v-for="item in records"
          :key="item.id"
          class="border-b border-border/60 align-top text-sm"
        >
          <td class="py-3 pr-4">
            <Checkbox
              :model-value="isSelected(item.id)"
              @update:model-value="toggleSelect(item.id, Boolean($event))"
            >
              <span class="sr-only">选择 {{ item.email }}</span>
            </Checkbox>
          </td>
          <td class="py-3 pr-5">
            <div class="font-medium text-foreground break-all">{{ item.email }}</div>
            <div v-if="item.account_id" class="mt-1 text-xs text-muted-foreground break-all">
              账号 ID：{{ item.account_id }}
            </div>
            <div v-if="item.account?.group_name" class="mt-1 text-xs text-muted-foreground">
              分组：{{ item.account.group_name }}
            </div>
            <div v-if="item.account?.plan_label" class="mt-1 text-xs text-muted-foreground">
              套餐：{{ item.account.plan_label }}
            </div>
            <div v-if="item.notes" class="mt-1 max-w-[16rem] whitespace-pre-wrap break-words text-xs text-muted-foreground">
              备注：{{ item.notes }}
            </div>
          </td>
          <td class="py-3 pr-5">
            <div class="flex flex-wrap items-center gap-1.5">
              <span class="font-mono text-xs break-all text-foreground">
                {{ isRevealed(item.id, 'password') ? (item.password || '—') : maskValue(item.password) }}
              </span>
              <Button
                size="xs"
                variant="outline"
                :disabled="!item.password"
                @click="toggleReveal(item.id, 'password')"
              >
                {{ isRevealed(item.id, 'password') ? '隐藏' : '显示' }}
              </Button>
              <Button
                size="xs"
                variant="outline"
                :disabled="!item.password"
                @click="copyValue(item.password, '密码')"
              >
                复制
              </Button>
            </div>
          </td>
          <td class="py-3 pr-5">
            <div class="flex flex-wrap items-center gap-1.5">
              <span class="font-mono text-xs break-all text-foreground">
                {{ isRevealed(item.id, 'twofa') ? (item.twofa || '—') : maskValue(item.twofa) }}
              </span>
              <Button
                size="xs"
                variant="outline"
                :disabled="!item.twofa"
                @click="toggleReveal(item.id, 'twofa')"
              >
                {{ isRevealed(item.id, 'twofa') ? '隐藏' : '显示' }}
              </Button>
              <Button
                size="xs"
                variant="outline"
                :disabled="!item.twofa"
                @click="copyValue(item.twofa, '2FA')"
              >
                复制
              </Button>
            </div>
          </td>
          <td class="py-3 pr-5">
            <div class="flex flex-wrap items-center gap-1.5 whitespace-nowrap">
              <StateBadge :tone="badgeTone(item.pool_status_tone)" size="xs">
                {{ item.pool_status_label }}
              </StateBadge>
              <StateBadge :tone="badgeTone(item.account_status_tone)" size="xs">
                {{ item.account_status_label }}
              </StateBadge>
            </div>
            <div v-if="item.account?.status_reason" class="mt-1 max-w-[15rem] text-xs text-muted-foreground">
              {{ item.account.status_reason }}
            </div>
          </td>
          <td class="py-3 pr-5">
            <div class="space-y-1.5">
              <div>
                <div class="flex flex-wrap items-center gap-1.5">
                  <span class="text-[11px] font-medium text-muted-foreground">AT</span>
                  <span class="text-xs text-foreground">{{ formatUnix(item.at_expires_at) }}</span>
                  <StateBadge
                    v-if="item.account"
                    :tone="badgeTone(item.at_expiry_tone)"
                    size="xs"
                  >
                    {{ item.at_expiry_label }}
                  </StateBadge>
                </div>
                <div
                  v-if="item.at_expires_in_seconds !== null"
                  class="mt-0.5 text-xs"
                  :class="item.at_expired ? 'text-rose-600' : (item.at_expiry_state === 'expiring' ? 'text-amber-600' : 'text-muted-foreground')"
                >
                  {{ formatRemaining(item.at_expires_in_seconds) }}
                </div>
              </div>
              <div class="border-t border-border/40 pt-1.5">
                <div class="flex flex-wrap items-center gap-1.5">
                  <span class="text-[11px] font-medium text-muted-foreground">RT</span>
                  <span class="text-xs text-foreground">{{ formatRtExpiry(item) }}</span>
                  <StateBadge
                    v-if="item.account && item.rt_expires_at !== null"
                    :tone="badgeTone(item.rt_expiry_tone)"
                    size="xs"
                  >
                    {{ item.rt_expiry_label }}
                  </StateBadge>
                </div>
                <div
                  v-if="item.rt_expires_in_seconds !== null"
                  class="mt-0.5 text-xs"
                  :class="item.rt_expired ? 'text-rose-600' : (item.rt_expiry_state === 'expiring' ? 'text-amber-600' : 'text-muted-foreground')"
                >
                  {{ formatRemaining(item.rt_expires_in_seconds) }}
                </div>
              </div>
            </div>
          </td>
          <td class="py-3 pr-3">
            <div class="flex justify-end gap-2 whitespace-nowrap">
              <Button
                size="xs"
                variant="outline"
                :disabled="refreshBusy || refreshingIds.has(item.id)"
                @click="refreshOne(item)"
              >
                {{ refreshingIds.has(item.id) ? '刷新中...' : '刷新AT' }}
              </Button>
              <Button size="xs" variant="outline" :disabled="saving" @click="openEditModal(item)">
                编辑
              </Button>
              <Button size="xs" variant="outline" :disabled="deleteBusy" @click="openDeleteModal([item.id])">
                删除
              </Button>
            </div>
          </td>
        </tr>
      </TableShell>

      <ListPagination
        v-model:page="currentPage"
        v-model:page-size="pageSize"
        :total-count="total"
        :page-size-options="pageSizeOptions"
        unit="条凭据"
        :disabled="loading"
      >
        <template #summary="{ visibleCount, totalCount, unit }">
          <span>当前展示 {{ visibleCount }} / {{ totalCount }} {{ unit }}</span>
        </template>
      </ListPagination>
    </PagePanel>

    <ModalShell
      :open="showFormModal"
      :aria-label="editingId ? '编辑凭据' : '新增凭据'"
      :z-index="120"
    >
      <ModalHeader
        :title="editingId ? '编辑凭据' : '新增凭据'"
        subtitle="邮箱用于关联原账号管理；密码和 2FA 单独保存在凭据管理中，不会被原账号刷新覆盖。"
        :close-disabled="saving"
        compact
        @close="closeFormModal"
      />
      <ModalBody>
        <div class="grid grid-cols-1 gap-3">
          <label class="block text-xs">
            <span class="ui-field-label">邮箱（账号）</span>
            <Input
              :model-value="form.email"
              type="email"
              block
              placeholder="name@example.com"
              :disabled="saving"
              @update:model-value="form.email = $event.trim()"
            />
          </label>
          <label class="block text-xs">
            <span class="ui-field-label">密码</span>
            <Input
              :model-value="form.password"
              type="text"
              block
              root-class="font-mono"
              placeholder="密码"
              :disabled="saving"
              @update:model-value="form.password = $event"
            />
          </label>
          <label class="block text-xs">
            <span class="ui-field-label">2FA 密钥</span>
            <Input
              :model-value="form.twofa"
              type="text"
              block
              root-class="font-mono"
              placeholder="TOTP 密钥"
              :disabled="saving"
              @update:model-value="form.twofa = $event.trim()"
            />
          </label>
          <label class="block text-xs">
            <span class="ui-field-label">备注</span>
            <textarea
              v-model.trim="form.notes"
              rows="3"
              class="ui-textarea-sm"
              placeholder="可选"
              :disabled="saving"
            ></textarea>
          </label>
        </div>
      </ModalBody>
      <ModalFooter :bordered="false">
        <Button size="xs" variant="outline" :disabled="saving" @click="closeFormModal">
          取消
        </Button>
        <Button
          size="xs"
          variant="primary"
          :disabled="saving || !form.email.trim()"
          @click="saveCredential"
        >
          {{ saving ? '保存中...' : '保存' }}
        </Button>
      </ModalFooter>
    </ModalShell>

    <ModalShell
      :open="showImportModal"
      aria-label="导入凭据"
      :z-index="120"
    >
      <ModalHeader
        title="导入凭据"
        subtitle="支持 11.txt / 12.txt（邮箱----密码----2FA）和完整版 .jsonl；完整版会同时把 account 写入原账号管理。"
        :close-disabled="importing"
        compact
        @close="closeImportModal"
      />
      <ModalBody>
        <div class="grid grid-cols-1 gap-3">
          <div class="flex flex-wrap items-center gap-2">
            <Button size="sm" variant="outline" :disabled="importing" @click="openImportFileDialog">
              读取文件
            </Button>
            <span v-if="importFilename" class="text-xs text-muted-foreground">{{ importFilename }}</span>
          </div>
          <textarea
            v-model="importContent"
            rows="10"
            class="ui-textarea-sm font-mono"
            placeholder="粘贴 11.txt / 12.txt 内容，或完整版 .jsonl 内容"
            :disabled="importing"
          ></textarea>
          <div class="grid grid-cols-1 gap-3 md:grid-cols-2">
            <label class="block text-xs">
              <span class="ui-field-label">凭据同邮箱已存在时</span>
              <GroupedSelectMenu
                v-model="importDuplicateAction"
                :options="duplicateActionOptions"
                selected-indicator="none"
                block
                aria-label="凭据重复处理方式"
              />
            </label>
            <label class="block text-xs">
              <span class="ui-field-label">完整版原账号已存在时</span>
              <GroupedSelectMenu
                v-model="importAccountAction"
                :options="duplicateActionOptions"
                selected-indicator="none"
                block
                aria-label="原账号重复处理方式"
              />
            </label>
          </div>
          <SurfaceBox tone="muted" density="compact" wrap>
            默认「跳过」重复项，可在导入前切换为「更新」。完整版导入时，如果分组或代理在原环境不存在，会自动降级为未分组 / 默认出口并在结果中提示。
          </SurfaceBox>

          <SurfaceBox v-if="importResult" tone="muted" density="compact" wrap>
            <div class="space-y-1">
              <p class="font-medium text-foreground">导入结果</p>
              <p>
                凭据：新增 {{ importResult.credentials.added }} · 更新 {{ importResult.credentials.updated }} · 跳过 {{ importResult.credentials.skipped }} · 无效 {{ importResult.credentials.invalid }}
              </p>
              <p>
                原账号：新增 {{ importResult.accounts.added }} · 更新 {{ importResult.accounts.updated }} · 跳过 {{ importResult.accounts.skipped }} · 失败 {{ importResult.accounts.failed }}
              </p>
              <div v-if="importResult.errors.length" class="max-h-40 overflow-y-auto text-xs text-rose-600">
                <p v-for="(item, index) in importResult.errors" :key="`error-${index}`">
                  第 {{ item.line }} 行：{{ item.message }}
                </p>
                <p v-if="importResult.errors_truncated > 0">另有 {{ importResult.errors_truncated }} 条错误未显示</p>
              </div>
              <div v-if="importResult.warnings.length" class="max-h-40 overflow-y-auto text-xs text-amber-600">
                <p v-for="(item, index) in importResult.warnings" :key="`warning-${index}`">
                  {{ item }}
                </p>
                <p v-if="importResult.warnings_truncated > 0">另有 {{ importResult.warnings_truncated }} 条提示未显示</p>
              </div>
            </div>
          </SurfaceBox>
        </div>
      </ModalBody>
      <ModalFooter :bordered="false">
        <Button size="xs" variant="outline" :disabled="importing" @click="closeImportModal">
          关闭
        </Button>
        <Button
          size="xs"
          variant="primary"
          :disabled="importing || !importContent.trim()"
          @click="submitImport"
        >
          {{ importing ? '导入中...' : '开始导入' }}
        </Button>
      </ModalFooter>
    </ModalShell>

    <ModalShell
      :open="showDeleteModal"
      aria-label="删除凭据"
      :z-index="130"
    >
      <ModalHeader
        title="删除凭据"
        :subtitle="`已选择 ${deleteTargetIds.length} 条凭据，请选择删除范围。`"
        :close-disabled="deleteBusy"
        compact
        @close="closeDeleteModal"
      />
      <ModalBody>
        <div class="grid grid-cols-1 gap-2">
          <label
            v-for="option in deleteModeOptions"
            :key="option.value"
            class="flex cursor-pointer items-start gap-2 rounded-lg border border-border p-3 text-sm"
            :class="deleteMode === option.value ? 'bg-primary/5' : ''"
          >
            <input
              v-model="deleteMode"
              type="radio"
              name="credential-delete-mode"
              :value="option.value"
              :disabled="deleteBusy"
              class="mt-0.5"
            />
            <span class="min-w-0">
              <span class="block font-medium text-foreground">{{ option.label }}</span>
              <span class="mt-0.5 block text-xs text-muted-foreground">{{ option.description }}</span>
            </span>
          </label>
        </div>
        <SurfaceBox
          v-if="deleteMode === 'pool'"
          class="mt-3"
          tone="muted"
          density="compact"
          wrap
        >
          仅删除原账号管理中的账号，凭据记录保留，号池状态会变为「未入池」。
        </SurfaceBox>
        <SurfaceBox
          v-else-if="deleteMode === 'both'"
          class="mt-3"
          tone="danger"
          density="compact"
          wrap
        >
          将同时删除凭据记录和原账号管理中的关联账号，不可恢复。
        </SurfaceBox>
      </ModalBody>
      <ModalFooter :bordered="false">
        <Button size="xs" variant="outline" :disabled="deleteBusy" @click="closeDeleteModal">
          取消
        </Button>
        <Button
          size="xs"
          variant="primary"
          :disabled="deleteBusy || deleteTargetIds.length === 0"
          @click="confirmDelete"
        >
          {{ deleteBusy ? '删除中...' : '确认删除' }}
        </Button>
      </ModalFooter>
    </ModalShell>

    <ModalShell
      :open="showRefreshSettingsModal"
      aria-label="自动刷新设置"
      :z-index="125"
      max-width="clamp(34rem, 42vw, 46rem)"
    >
      <ModalHeader
        title="自动刷新设置（gpt-auth-bridge）"
        subtitle="通过桥的协议登录刷新原账号 AT（刷新模式见下）；凭据管理中的邮箱、密码、2FA 不会被修改。"
        :close-disabled="refreshSettingsSaving || refreshSchedulerRunning"
        compact
        @close="closeRefreshSettingsModal"
      />
      <ModalBody>
        <div class="grid grid-cols-1 gap-3">
          <SurfaceBox tone="muted" density="compact" wrap>
            <div class="flex flex-wrap items-center gap-2">
              <span class="text-foreground">桥状态：</span>
              <StateBadge v-if="refreshRuntime" :tone="refreshBridgeReady ? 'success' : 'danger'" size="xs">
                {{ refreshBridgeReady ? '已就绪' : '未连接/未就绪' }}
              </StateBadge>
              <span v-else class="text-xs text-muted-foreground">加载中...</span>
              <span v-if="refreshRuntime?.bridge?.url" class="text-xs text-muted-foreground">{{ refreshRuntime.bridge.url }}</span>
              <span v-if="refreshRuntime?.bridge?.error" class="w-full text-xs text-rose-600">{{ refreshRuntime.bridge.error }}</span>
            </div>
            <div v-if="refreshRuntime?.scheduler" class="mt-1 text-xs text-muted-foreground">
              调度器：{{ refreshRuntime.scheduler.running ? '运行中' : '未运行' }}
              <span v-if="refreshRuntime.scheduler.next_run_at"> · 下次检查 {{ formatIso(refreshRuntime.scheduler.next_run_at) }}</span>
              <span v-if="refreshRuntime.scheduler.last_run"> · 最近结果：{{ refreshLastRunText }}</span>
            </div>
          </SurfaceBox>

          <div class="grid grid-cols-1 gap-3 md:grid-cols-2">
            <SurfaceBox tag="label" density="compact" class="flex items-center gap-2">
              <Checkbox
                :model-value="refreshForm.enabled"
                :disabled="refreshSettingsSaving || refreshSchedulerRunning"
                @update:model-value="refreshForm.enabled = Boolean($event)"
              />
              启用自动刷新
            </SurfaceBox>
            <SurfaceBox tag="label" density="compact" class="flex items-center gap-2">
              <Checkbox
                :model-value="refreshForm.auto_create"
                :disabled="refreshSettingsSaving || refreshSchedulerRunning"
                @update:model-value="refreshForm.auto_create = Boolean($event)"
              />
              未入池凭据自动创建原账号
            </SurfaceBox>
            <label class="block text-xs">
              <span class="ui-field-label">检查间隔（分钟）</span>
              <Input
                :model-value="String(refreshForm.interval_minutes)"
                type="number"
                block
                :disabled="refreshSettingsSaving || refreshSchedulerRunning"
                @update:model-value="refreshForm.interval_minutes = Number($event) || 0"
              />
            </label>
            <label class="block text-xs">
              <span class="ui-field-label">AT 提前量（分钟）</span>
              <Input
                :model-value="String(refreshForm.threshold_minutes)"
                type="number"
                block
                :disabled="refreshSettingsSaving || refreshSchedulerRunning"
                @update:model-value="refreshForm.threshold_minutes = Number($event) || 0"
              />
            </label>
            <label class="block text-xs">
              <span class="ui-field-label">并发数量（1–5）</span>
              <Input
                :model-value="String(refreshForm.concurrency)"
                type="number"
                block
                :disabled="refreshSettingsSaving || refreshSchedulerRunning"
                @update:model-value="refreshForm.concurrency = Number($event) || 0"
              />
            </label>
            <label class="block text-xs">
              <span class="ui-field-label">刷新模式</span>
              <GroupedSelectMenu
                v-model="refreshForm.mode"
                :options="refreshModeOptions"
                selected-indicator="none"
                block
                :disabled="refreshSettingsSaving || refreshSchedulerRunning"
                aria-label="刷新模式"
              />
            </label>
          </div>

          <SurfaceBox tone="muted" density="compact" wrap>
            默认：每 10 分钟检查一次，AT 剩余 ≤ 24 小时（1440 分钟）、已过期或已失效的已入池凭据会自动调桥重登。
            session 模式获取 ChatGPT Web Session AT；all 模式获取 Codex OAuth 个人 RT/AT（当前只映射个人凭据）。
            单个账号登录最长约 15 分钟；失败账号冷却 30 分钟后才会再次自动尝试。
          </SurfaceBox>
        </div>
      </ModalBody>
      <ModalFooter :bordered="false">
        <Button
          v-if="refreshSchedulerLastResults.length"
          size="xs"
          variant="outline"
          :disabled="refreshSettingsSaving || refreshSchedulerRunning"
          @click="openLastSchedulerLogs"
        >
          查看上次刷新日志
        </Button>
        <Button
          size="xs"
          variant="outline"
          :disabled="refreshSettingsSaving || refreshSchedulerRunning"
          @click="runAutomaticRefreshNow"
        >
          {{ refreshSchedulerRunning ? '执行中...' : '立即执行一次自动刷新' }}
        </Button>
        <Button
          size="xs"
          variant="outline"
          :disabled="refreshSettingsSaving || refreshSchedulerRunning"
          @click="closeRefreshSettingsModal"
        >
          取消
        </Button>
        <Button
          size="xs"
          variant="primary"
          :disabled="refreshSettingsSaving || refreshSchedulerRunning"
          @click="saveRefreshSettings"
        >
          {{ refreshSettingsSaving ? '保存中...' : '保存设置' }}
        </Button>
      </ModalFooter>
    </ModalShell>

    <ModalShell
      :open="showRefreshLogsModal"
      aria-label="刷新结果与日志"
      :z-index="130"
      max-width="clamp(36rem, 50vw, 60rem)"
    >
      <ModalHeader
        title="AT 刷新结果与日志"
        :subtitle="refreshLogSubtitle || '桥返回的逐条刷新日志'"
        compact
        @close="closeRefreshLogsModal"
      />
      <ModalBody>
        <div v-if="!refreshLogResults.length" class="text-xs text-muted-foreground">没有可显示的刷新结果。</div>
        <div v-else class="flex max-h-[62vh] flex-col gap-3 overflow-y-auto pr-1">
          <SurfaceBox
            v-for="item in refreshLogResults"
            :key="`${item.id}:${item.email}`"
            density="compact"
            wrap
          >
            <div class="flex flex-wrap items-center gap-2">
              <span class="text-sm font-medium text-foreground">{{ item.email || item.id }}</span>
              <StateBadge :tone="refreshResultTone(item.status)" size="xs">
                {{ refreshResultLabel(item.status) }}
              </StateBadge>
              <span class="text-xs text-muted-foreground">{{ item.mode }} · {{ item.duration_ms ?? 0 }} ms</span>
            </div>
            <p
              v-if="item.message"
              class="mt-1 text-xs"
              :class="item.status === 'failed' ? 'text-rose-600' : 'text-muted-foreground'"
            >
              {{ item.message }}
            </p>
            <div v-if="item.logs?.length" class="mt-2 rounded-md border border-border/60 bg-muted/30 p-2">
              <div
                v-for="(entry, index) in item.logs"
                :key="index"
                class="flex gap-2 font-mono text-[11px] leading-5"
              >
                <span class="shrink-0 text-muted-foreground">{{ formatLogTime(entry.time) }}</span>
                <span
                  class="shrink-0"
                  :class="entry.level === 'error' ? 'text-rose-600' : (entry.level === 'warn' ? 'text-amber-600' : 'text-muted-foreground')"
                >
                  {{ entry.level }}
                </span>
                <span class="min-w-0 break-all text-foreground">{{ entry.msg }}</span>
              </div>
            </div>
            <p v-else class="mt-2 text-xs text-muted-foreground">桥没有返回逐条日志。</p>
          </SurfaceBox>
        </div>
      </ModalBody>
      <ModalFooter :bordered="false">
        <Button size="xs" variant="outline" @click="closeRefreshLogsModal">关闭</Button>
      </ModalFooter>
    </ModalShell>

    <input
      ref="importFileInputRef"
      type="file"
      accept=".txt,.jsonl,.json,text/plain,application/json"
      class="hidden"
      @change="handleImportFileChange"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { Button, Checkbox, EmptyState, GroupedSelectMenu, Input, TableShell } from 'nanocat-ui'
import type { ActionMenuItem } from 'nanocat-ui'
import { credentialRefreshApi, credentialsApi } from '@/api/credentials'
import type {
  CredentialAccountStatusFilter,
  CredentialDeleteMode,
  CredentialDuplicateAction,
  CredentialExpiryFilter,
  CredentialImportResult,
  CredentialListParams,
  CredentialPoolStatusFilter,
  CredentialRecord,
  CredentialRefreshBatchResponse,
  CredentialRefreshItemResult,
  CredentialRefreshMode,
  CredentialRefreshRuntimeStatus,
  CredentialRefreshSettingsPatch,
  CredentialSummary,
  CredentialTone,
} from '@/api/credentials'
import FilterToolbar from '@/components/ai/FilterToolbar.vue'
import FloatingActionMenu from '@/components/ai/FloatingActionMenu.vue'
import ListPagination from '@/components/ai/ListPagination.vue'
import ModalBody from '@/components/ai/ModalBody.vue'
import ModalFooter from '@/components/ai/ModalFooter.vue'
import ModalHeader from '@/components/ai/ModalHeader.vue'
import ModalShell from '@/components/ai/ModalShell.vue'
import PagePanel from '@/components/ai/PagePanel.vue'
import StateBadge from '@/components/ai/StateBadge.vue'
import SurfaceBox from '@/components/ai/SurfaceBox.vue'
import { actionMenuGroups } from '@/components/ai/menuItems'
import { useConfirmDialog } from '@/composables/useConfirmDialog'
import { useListLayoutPreference } from '@/composables/useListLayoutPreference'
import { usePageRuntime } from '@/composables/usePageRuntime'
import { useToast } from '@/composables/useToast'
import { writeClipboardText } from '@/lib/clipboard'
import { saveBlob } from '@/lib/downloads'
import { errorMessage } from '@/lib/errorMessage'

defineOptions({ name: 'Credentials' })

type ExpiryOption = 'all' | 'expired' | '1h' | '6h' | '12h' | '1d' | '2d' | '3d' | '7d' | 'custom'
type CustomExpiryUnit = 'hours' | 'days'
type BadgeTone = 'success' | 'danger' | 'warning' | 'info' | 'muted'

const PAGE_SIZE_OPTIONS = [20, 50, 100]
const toast = useToast()
const confirmDialog = useConfirmDialog()
const pageRuntime = usePageRuntime('credentials')
const { isWorkspaceLayout } = useListLayoutPreference()

const loading = ref(false)
const keyword = ref('')
const poolStatusFilter = ref<CredentialPoolStatusFilter>('all')
const statusFilter = ref<CredentialAccountStatusFilter>('all')
const expiryOption = ref<ExpiryOption>('all')
const customExpiryValue = ref('1')
const customExpiryUnit = ref<CustomExpiryUnit>('days')
const currentPage = ref(1)
const pageSize = ref(50)
const records = ref<CredentialRecord[]>([])
const total = ref(0)
const allTotal = ref(0)
const summary = ref<CredentialSummary>({
  total: 0,
  in_pool: 0,
  not_in_pool: 0,
  normal: 0,
  limited: 0,
  abnormal: 0,
  disabled: 0,
  expired: 0,
  expiring: 0,
})
const selectedIds = ref<Set<string>>(new Set())
const revealed = ref<Set<string>>(new Set())

const poolStatusOptions = [
  { label: '全部号池状态', value: 'all' },
  { label: '已入池', value: 'in_pool' },
  { label: '未入池', value: 'not_in_pool' },
] as const

const statusOptions = [
  { label: '全部账号状态', value: 'all' },
  { label: '正常', value: 'normal' },
  { label: '限流', value: 'limited' },
  { label: '异常', value: 'abnormal' },
  { label: '禁用', value: 'disabled' },
] as const

const expiryOptions = [
  { label: 'AT 到期：全部', value: 'all' },
  { label: '已过期', value: 'expired' },
  { label: '1 小时内', value: '1h' },
  { label: '6 小时内', value: '6h' },
  { label: '12 小时内', value: '12h' },
  { label: '1 天内', value: '1d' },
  { label: '2 天内', value: '2d' },
  { label: '3 天内', value: '3d' },
  { label: '7 天内', value: '7d' },
  { label: '自定义', value: 'custom' },
] as const

const customExpiryUnitOptions = [
  { label: '小时', value: 'hours' },
  { label: '天', value: 'days' },
] as const

const duplicateActionOptions = [
  { label: '跳过（保留原有）', value: 'skip' },
  { label: '更新（覆盖原有）', value: 'update' },
] as const

const deleteModeOptions: { value: CredentialDeleteMode; label: string; description: string }[] = [
  {
    value: 'record',
    label: '仅删除凭据记录',
    description: '只从凭据管理删除，原账号管理保持不变。',
  },
  {
    value: 'pool',
    label: '仅删除原账号管理账号',
    description: '凭据记录保留，关联的原账号被删除后显示为未入池。',
  },
  {
    value: 'both',
    label: '两边都删除',
    description: '同时删除凭据记录和原账号管理中的关联账号。',
  },
]

const customExpiryMinutes = computed(() => {
  const value = Number(customExpiryValue.value)
  if (!Number.isFinite(value) || value <= 0) return 0
  return Math.max(1, Math.round(value * (customExpiryUnit.value === 'days' ? 1440 : 60)))
})

function expiryQuery(): { at_expiry: CredentialExpiryFilter; at_expiry_minutes: number } {
  if (expiryOption.value === 'all') return { at_expiry: 'all', at_expiry_minutes: 0 }
  if (expiryOption.value === 'expired') return { at_expiry: 'expired', at_expiry_minutes: 0 }
  if (expiryOption.value === 'custom') {
    const minutes = customExpiryMinutes.value
    return minutes > 0
      ? { at_expiry: 'within', at_expiry_minutes: minutes }
      : { at_expiry: 'all', at_expiry_minutes: 0 }
  }
  const presetMinutes: Record<Exclude<ExpiryOption, 'all' | 'expired' | 'custom'>, number> = {
    '1h': 60,
    '6h': 360,
    '12h': 720,
    '1d': 1440,
    '2d': 2880,
    '3d': 4320,
    '7d': 10080,
  }
  return { at_expiry: 'within', at_expiry_minutes: presetMinutes[expiryOption.value] }
}

function activeFilters() {
  return {
    keyword: keyword.value.trim(),
    pool_status: poolStatusFilter.value,
    status: statusFilter.value,
    ...expiryQuery(),
  }
}

const selectedCount = computed(() => selectedIds.value.size)
const allVisibleSelected = computed(() =>
  records.value.length > 0 && records.value.every(item => selectedIds.value.has(item.id)),
)
const someVisibleSelected = computed(() =>
  records.value.some(item => selectedIds.value.has(item.id)) && !allVisibleSelected.value,
)

function isSelected(id: string) {
  return selectedIds.value.has(id)
}

function toggleSelect(id: string, checked: boolean) {
  const next = new Set(selectedIds.value)
  if (checked) next.add(id)
  else next.delete(id)
  selectedIds.value = next
}

function toggleSelectAllVisible(checked: boolean) {
  const next = new Set(selectedIds.value)
  for (const item of records.value) {
    if (checked) next.add(item.id)
    else next.delete(item.id)
  }
  selectedIds.value = next
}

function clearSelection() {
  selectedIds.value = new Set()
}

function revealKey(id: string, field: 'password' | 'twofa') {
  return `${id}:${field}`
}

function isRevealed(id: string, field: 'password' | 'twofa') {
  return revealed.value.has(revealKey(id, field))
}

function toggleReveal(id: string, field: 'password' | 'twofa') {
  const key = revealKey(id, field)
  const next = new Set(revealed.value)
  if (next.has(key)) next.delete(key)
  else next.add(key)
  revealed.value = next
}

function maskValue(value: string) {
  return value ? '••••••••' : '—'
}

async function copyValue(value: string, label: string) {
  if (!value) {
    toast.warning(`当前凭据没有可复制的${label}`)
    return
  }
  try {
    await writeClipboardText(value)
    toast.success(`${label}已复制`)
  } catch (error) {
    toast.error(`复制${label}失败：${errorMessage(error)}`)
  }
}

function badgeTone(tone?: CredentialTone | string): BadgeTone {
  if (tone === 'error' || tone === 'danger') return 'danger'
  if (tone === 'success' || tone === 'warning' || tone === 'info') return tone
  return 'muted'
}

function pad2(value: number) {
  return String(value).padStart(2, '0')
}

function formatDate(date: Date) {
  return `${date.getFullYear()}-${pad2(date.getMonth() + 1)}-${pad2(date.getDate())} ${pad2(date.getHours())}:${pad2(date.getMinutes())}`
}

function formatUnix(seconds: number | null) {
  if (!seconds) return '—'
  return formatDate(new Date(seconds * 1000))
}

function formatIso(iso: string | null) {
  if (!iso) return '—'
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? '—' : formatDate(date)
}

function formatRtExpiry(item: CredentialRecord) {
  if (item.rt_expires_at !== null) return formatIso(item.rt_expires_at_iso)
  return item.pool_status === 'in_pool' ? '未知' : '—'
}

function formatRemaining(seconds: number) {
  const totalSeconds = Math.max(0, Math.floor(Math.abs(seconds)))
  const days = Math.floor(totalSeconds / 86400)
  const hours = Math.floor((totalSeconds % 86400) / 3600)
  const minutes = Math.floor((totalSeconds % 3600) / 60)
  let text = ''
  if (days > 0) text = `${days} 天${hours > 0 ? ` ${hours} 小时` : ''}`
  else if (hours > 0) text = `${hours} 小时${minutes > 0 ? ` ${minutes} 分钟` : ''}`
  else text = `${Math.max(1, minutes)} 分钟`
  return seconds <= 0 ? `已过期 ${text}` : `剩余 ${text}`
}

let loadSeq = 0
let keywordTimer: number | null = null

async function loadData(silent = false) {
  const seq = ++loadSeq
  loading.value = true
  const params: CredentialListParams = {
    page: currentPage.value,
    page_size: pageSize.value,
    keyword: keyword.value.trim(),
    ...poolStatusFilter.value !== 'all' ? { pool_status: poolStatusFilter.value } : {},
    ...statusFilter.value !== 'all' ? { status: statusFilter.value } : {},
    ...expiryQuery(),
  }
  try {
    const response = await credentialsApi.list(params)
    if (seq !== loadSeq) return
    const maxPage = Math.max(1, Math.ceil(response.total / response.page_size))
    if (response.page > maxPage) {
      currentPage.value = maxPage
      return
    }
    records.value = response.items || []
    total.value = Number(response.total || 0)
    allTotal.value = Number(response.all_total || 0)
    summary.value = response.summary || summary.value
    const currentRecordIds = new Set(records.value.map(item => item.id))
    selectedIds.value = new Set([...selectedIds.value].filter(id => currentRecordIds.has(id)))
  } catch (error) {
    if (seq === loadSeq && !silent) {
      toast.error(`加载凭据失败：${errorMessage(error)}`)
    }
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

function scheduleKeywordReload() {
  if (keywordTimer !== null) window.clearTimeout(keywordTimer)
  keywordTimer = window.setTimeout(() => {
    keywordTimer = null
    if (currentPage.value !== 1) {
      currentPage.value = 1
      return
    }
    void loadData(true)
  }, 250)
}

watch(keyword, () => {
  clearSelection()
  scheduleKeywordReload()
})

watch(
  [poolStatusFilter, statusFilter, expiryOption, customExpiryValue, customExpiryUnit],
  () => {
    clearSelection()
    if (currentPage.value !== 1) {
      currentPage.value = 1
      return
    }
    void loadData(true)
  },
)

watch([currentPage, pageSize], () => {
  clearSelection()
  if (pageSize.value > 0 && currentPage.value >= 1) {
    void loadData(true)
  }
})

onBeforeUnmount(() => {
  if (keywordTimer !== null) window.clearTimeout(keywordTimer)
})

let ready = false
pageRuntime.onActivate(({ initial }) => {
  if (initial) {
    ready = true
    void loadData(true)
    return
  }
  if (!ready) return
  if (showFormModal.value || showImportModal.value || showDeleteModal.value) return
  void loadData(true)
})

// 新增 / 编辑凭据
const showFormModal = ref(false)
const saving = ref(false)
const editingId = ref('')
const form = reactive({
  email: '',
  password: '',
  twofa: '',
  notes: '',
})

function resetForm() {
  form.email = ''
  form.password = ''
  form.twofa = ''
  form.notes = ''
}

function openCreateModal() {
  editingId.value = ''
  resetForm()
  showFormModal.value = true
}

function openEditModal(item: CredentialRecord) {
  editingId.value = item.id
  form.email = item.email
  form.password = item.password
  form.twofa = item.twofa
  form.notes = item.notes
  showFormModal.value = true
}

function closeFormModal() {
  if (saving.value) return
  showFormModal.value = false
  editingId.value = ''
  resetForm()
}

async function saveCredential() {
  const email = form.email.trim()
  if (!email) {
    toast.warning('请填写邮箱')
    return
  }
  saving.value = true
  try {
    if (editingId.value) {
      await credentialsApi.update(editingId.value, {
        email,
        password: form.password,
        twofa: form.twofa.trim(),
        notes: form.notes.trim(),
      })
      toast.success('凭据已更新')
    } else {
      await credentialsApi.create({
        email,
        password: form.password,
        twofa: form.twofa.trim(),
        notes: form.notes.trim(),
      })
      toast.success('凭据已新增')
    }
    showFormModal.value = false
    editingId.value = ''
    resetForm()
    await loadData(true)
  } catch (error) {
    toast.error(`保存失败：${errorMessage(error)}`)
  } finally {
    saving.value = false
  }
}

// 导入
const showImportModal = ref(false)
const importing = ref(false)
const importContent = ref('')
const importFilename = ref('')
const importDuplicateAction = ref<CredentialDuplicateAction>('skip')
const importAccountAction = ref<CredentialDuplicateAction>('skip')
const importResult = ref<CredentialImportResult | null>(null)
const importFileInputRef = ref<HTMLInputElement | null>(null)

function openImportModal() {
  importContent.value = ''
  importFilename.value = ''
  importDuplicateAction.value = 'skip'
  importAccountAction.value = 'skip'
  importResult.value = null
  showImportModal.value = true
}

function closeImportModal() {
  if (importing.value) return
  showImportModal.value = false
  importResult.value = null
}

function openImportFileDialog() {
  if (importing.value) return
  importFileInputRef.value?.click()
}

async function handleImportFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  try {
    if (file.size > 10 * 1024 * 1024) {
      toast.warning('文件超过 10MB 限制')
      return
    }
    importContent.value = await file.text()
    importFilename.value = file.name
  } catch (error) {
    toast.error(`读取文件失败：${errorMessage(error)}`)
  } finally {
    input.value = ''
  }
}

async function submitImport() {
  const content = importContent.value
  if (!content.trim()) {
    toast.warning('请粘贴或选择要导入的内容')
    return
  }
  importing.value = true
  try {
    const result = await credentialsApi.importContent({
      content,
      filename: importFilename.value,
      duplicate_action: importDuplicateAction.value,
      account_action: importAccountAction.value,
    })
    importResult.value = result
    const credentialChanges = result.credentials.added + result.credentials.updated
    const accountChanges = result.accounts.added + result.accounts.updated
    if (result.errors.length > 0) {
      toast.warning(`导入完成，但有 ${result.errors.length} 条无效/失败记录`)
    } else {
      toast.success(`导入完成：凭据 ${credentialChanges} 条，原账号 ${accountChanges} 条`)
    }
    if (credentialChanges > 0 || accountChanges > 0) {
      await loadData(true)
    }
  } catch (error) {
    toast.error(`导入失败：${errorMessage(error)}`)
  } finally {
    importing.value = false
  }
}

// 删除
const showDeleteModal = ref(false)
const deleteBusy = ref(false)
const deleteTargetIds = ref<string[]>([])
const deleteMode = ref<CredentialDeleteMode>('record')

const deleteMenuItems = computed<ActionMenuItem[]>(() => [
  { key: 'record', label: '仅删除凭据记录' },
  { key: 'pool', label: '仅删除原账号管理账号' },
  { key: 'both', label: '两边都删除' },
])

function openDeleteModal(ids: string[], mode: CredentialDeleteMode = 'record') {
  deleteTargetIds.value = [...ids]
  deleteMode.value = mode
  showDeleteModal.value = true
}

function closeDeleteModal() {
  if (deleteBusy.value) return
  showDeleteModal.value = false
  deleteTargetIds.value = []
}

function handleDeleteAction(key: string) {
  const ids = [...selectedIds.value]
  if (!ids.length) {
    toast.warning('请先勾选要删除的凭据')
    return
  }
  const mode: CredentialDeleteMode = key === 'pool' || key === 'both' ? key : 'record'
  openDeleteModal(ids, mode)
}

async function confirmDelete() {
  if (!deleteTargetIds.value.length) return
  deleteBusy.value = true
  try {
    const result = await credentialsApi.deleteMany(deleteTargetIds.value, deleteMode.value)
    const parts: string[] = []
    if (result.records_deleted > 0) parts.push(`删除凭据 ${result.records_deleted} 条`)
    if (result.pool_removed > 0) parts.push(`删除原账号 ${result.pool_removed} 个`)
    if (result.unlinked > 0) parts.push(`${result.unlinked} 条未关联原账号`)
    toast.success(parts.length ? `删除完成：${parts.join('，')}` : '删除完成')
    if (deleteMode.value !== 'record') {
      clearSelection()
    } else {
      clearSelection()
    }
    showDeleteModal.value = false
    deleteTargetIds.value = []
    await loadData(true)
  } catch (error) {
    toast.error(`删除失败：${errorMessage(error)}`)
  } finally {
    deleteBusy.value = false
  }
}

// 导出
const exportBusy = ref(false)

function exportSubtitle(scope: string, variant: string) {
  const variantLabel = variant === 'full' ? '完整版 .jsonl' : '凭据版 TXT'
  const scopeLabel = scope === 'filtered' ? '当前筛选' : scope === 'selected' ? '已勾选' : '全部记录'
  return `${scopeLabel} · ${variantLabel}`
}

const exportMenuItems = computed<ActionMenuItem[]>(() => {
  const filteredCount = total.value
  const selected = selectedCount.value
  const all = allTotal.value
  return actionMenuGroups(
    [
      {
        key: 'filtered_credentials',
        label: `当前筛选 · 凭据版 (${filteredCount})`,
        disabled: filteredCount === 0,
      },
      {
        key: 'filtered_full',
        label: `当前筛选 · 完整版 .jsonl (${filteredCount})`,
        disabled: filteredCount === 0,
      },
    ],
    [
      {
        key: 'selected_credentials',
        label: `已勾选 · 凭据版${selected ? ` (${selected})` : ''}`,
        disabled: selected === 0,
      },
      {
        key: 'selected_full',
        label: `已勾选 · 完整版 .jsonl${selected ? ` (${selected})` : ''}`,
        disabled: selected === 0,
      },
    ],
    [
      {
        key: 'all_credentials',
        label: `全部记录 · 凭据版 (${all})`,
        disabled: all === 0,
      },
      {
        key: 'all_full',
        label: `全部记录 · 完整版 .jsonl (${all})`,
        disabled: all === 0,
      },
    ],
  )
})

async function handleExportAction(key: string) {
  const [scopeKey, variantKey] = key.split('_') as ['filtered' | 'selected' | 'all', 'credentials' | 'full']
  if (!scopeKey || !variantKey) return
  const variant = variantKey === 'full' ? 'full' : 'credentials'
  if (expiryOption.value === 'custom' && customExpiryMinutes.value <= 0) {
    toast.warning('自定义到期时间必须大于 0')
    return
  }
  const count = scopeKey === 'filtered' ? total.value : scopeKey === 'selected' ? selectedCount.value : allTotal.value
  if (count <= 0) {
    toast.warning(scopeKey === 'selected' ? '请先勾选要导出的凭据' : '暂无可导出的凭据')
    return
  }
  const subtitle = exportSubtitle(scopeKey, variant)
  const confirmed = await confirmDialog.ask({
    title: `导出${subtitle}`,
    message: variant === 'full'
      ? `即将导出 ${count} 条凭据及其关联的原账号信息（包含 AT/RT 等敏感信息），完整版 .jsonl 可再次导入并写回原账号管理。请只在可信环境保存。`
      : `即将导出 ${count} 条凭据为 邮箱----密码----2FA 文本。文件包含敏感信息，请只在可信环境保存。`,
    confirmText: `导出 ${variant === 'full' ? '完整版' : '凭据版'}`,
    cancelText: '取消',
  })
  if (!confirmed) return
  exportBusy.value = true
  try {
    const payload = {
      scope: scopeKey,
      variant,
      ...(scopeKey === 'selected' ? { ids: [...selectedIds.value] } : {}),
      ...(scopeKey === 'filtered' ? activeFilters() : {}),
    }
    const fallback = variant === 'full' ? 'credentials-full.jsonl' : 'credentials.txt'
    const result = await credentialsApi.exportFile(payload, fallback)
    saveBlob(result.blob, result.filename)
    toast.success(`已导出 ${result.exported} 条凭据${result.skipped > 0 ? `，跳过 ${result.skipped} 条` : ''}`)
  } catch (error) {
    toast.error(`导出失败：${errorMessage(error)}`)
  } finally {
    exportBusy.value = false
  }
}

// 手动刷新 AT
const refreshingIds = ref<Set<string>>(new Set())
const refreshBatchBusy = ref(false)
const refreshBusy = computed(() => refreshBatchBusy.value || refreshingIds.value.size > 0)
const showRefreshLogsModal = ref(false)
const refreshLogResults = ref<CredentialRefreshItemResult[]>([])
const refreshLogSubtitle = ref('')
const refreshModeOptions = [
  { label: 'session（ChatGPT Web Session）', value: 'session' },
  { label: 'all（Codex OAuth 个人 RT/AT）', value: 'all' },
] as const

function setRefreshing(id: string, active: boolean) {
  const next = new Set(refreshingIds.value)
  if (active) next.add(id)
  else next.delete(id)
  refreshingIds.value = next
}

function announceRefreshItem(item: CredentialRefreshItemResult) {
  const label = item.email || item.id
  if (item.status === 'success') {
    const action = item.account_action === 'created'
      ? '（已创建原账号）'
      : item.account_action === 'updated'
        ? '（已更新原账号）'
        : ''
    toast.success(`${label} 刷新成功${action}`)
  } else if (item.status === 'skipped') {
    toast.warning(`${label}：${item.message}`)
  } else {
    toast.error(`${label} 刷新失败：${item.message}`)
  }
}

function refreshResultLabel(status: CredentialRefreshItemResult['status']) {
  if (status === 'success') return '成功'
  if (status === 'skipped') return '跳过'
  return '失败'
}

function refreshResultTone(status: CredentialRefreshItemResult['status']) {
  if (status === 'success') return 'success'
  if (status === 'skipped') return 'warning'
  return 'danger'
}

function formatLogTime(value: string) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return `${pad2(date.getHours())}:${pad2(date.getMinutes())}:${pad2(date.getSeconds())}`
}

function openRefreshLogs(results: CredentialRefreshItemResult[], subtitle: string) {
  refreshLogResults.value = Array.isArray(results) ? [...results] : []
  refreshLogSubtitle.value = subtitle
  showRefreshLogsModal.value = true
}

function closeRefreshLogsModal() {
  showRefreshLogsModal.value = false
}

async function refreshOne(item: CredentialRecord) {
  if (refreshBusy.value || refreshingIds.value.has(item.id)) return
  setRefreshing(item.id, true)
  try {
    const response = await credentialRefreshApi.refreshOne(item.id)
    announceRefreshItem(response.item)
    openRefreshLogs([response.item], '单个账号手动刷新')
    await loadData(true)
  } catch (error) {
    toast.error(`刷新失败：${errorMessage(error)}`)
  } finally {
    setRefreshing(item.id, false)
  }
}

const refreshMenuItems = computed<ActionMenuItem[]>(() => actionMenuGroups(
  [
    {
      key: 'selected',
      label: `刷新已勾选${selectedCount.value ? ` (${selectedCount.value})` : ''}`,
      disabled: selectedCount.value === 0,
    },
  ],
  [
    {
      key: 'filtered',
      label: `刷新当前筛选 (${total.value})`,
      disabled: total.value === 0,
    },
  ],
  [
    {
      key: 'all',
      label: `刷新全部 (${allTotal.value})`,
      disabled: allTotal.value === 0,
    },
  ],
))

async function handleRefreshAction(key: string) {
  if (refreshBusy.value) return
  if (key !== 'selected' && key !== 'filtered' && key !== 'all') return
  const count = key === 'selected' ? selectedCount.value : key === 'filtered' ? total.value : allTotal.value
  if (count <= 0) {
    toast.warning('没有可刷新的凭据')
    return
  }
  if (key === 'filtered' && expiryOption.value === 'custom' && customExpiryMinutes.value <= 0) {
    toast.warning('自定义到期时间必须大于 0')
    return
  }
  const scopeLabel = key === 'selected' ? '已勾选' : key === 'filtered' ? '当前筛选' : '全部'
  const confirmed = await confirmDialog.ask({
    title: `刷新${scopeLabel}凭据的 AT`,
    message: `将通过 gpt-auth-bridge 按当前刷新设置（session / all）对${scopeLabel}的 ${count} 条凭据执行协议登录，并把新的 access_token 写回原账号管理（未入池时按设置自动创建）。单个账号可能需要数分钟，期间请保持桥和本服务运行。`,
    confirmText: `开始刷新 ${count} 条`,
    cancelText: '取消',
  })
  if (!confirmed) return
  refreshBatchBusy.value = true
  try {
    const payload = key === 'selected'
      ? { scope: 'selected' as const, ids: [...selectedIds.value] }
      : key === 'filtered'
        ? { scope: 'filtered' as const, ...activeFilters() }
        : { scope: 'all' as const }
    const result = await credentialRefreshApi.refreshMany(payload)
    const summary = `刷新完成：成功 ${result.success}，失败 ${result.failed}，跳过 ${result.skipped}`
    if (result.failed > 0) toast.warning(summary)
    else toast.success(summary)
    const firstFailure = result.results.find(item => item.status === 'failed')
    if (firstFailure) toast.error(`${firstFailure.email || firstFailure.id}：${firstFailure.message}`)
    if (result.results.length) openRefreshLogs(result.results, `手动批量刷新 · ${scopeLabel}`)
    await loadData(true)
  } catch (error) {
    toast.error(`刷新失败：${errorMessage(error)}`)
  } finally {
    refreshBatchBusy.value = false
  }
}

// 自动刷新设置
const showRefreshSettingsModal = ref(false)
const refreshSettingsSaving = ref(false)
const refreshSchedulerRunning = ref(false)
const refreshRuntime = ref<CredentialRefreshRuntimeStatus | null>(null)
const refreshForm = reactive({
  enabled: true,
  interval_minutes: 10,
  threshold_minutes: 1440,
  concurrency: 1,
  auto_create: true,
  mode: 'session' as CredentialRefreshMode,
})
const refreshBridgeReady = computed(() => Boolean(refreshRuntime.value?.bridge?.ready))
const refreshSchedulerLastResults = computed(() => refreshRuntime.value?.scheduler?.last_run?.results || [])
const refreshLastRunText = computed(() => {
  const run = refreshRuntime.value?.scheduler?.last_run
  if (!run) return ''
  const labels: Record<string, string> = {
    success: '成功',
    partial: '部分成功',
    failed: '失败',
    no_due: '无到期账号',
    disabled: '已关闭',
    bridge_unavailable: '桥不可用',
  }
  const status = labels[run.status || ''] || run.status || '未知'
  const parts = [status]
  if (run.requested) parts.push(`请求 ${run.requested}`, `成功 ${run.success}`, `失败 ${run.failed}`)
  if (run.message && !run.requested) parts.push(run.message)
  return parts.join(' · ')
})

function applyRefreshRuntime(status: CredentialRefreshRuntimeStatus) {
  refreshRuntime.value = status
  Object.assign(refreshForm, status.settings)
}

function openLastSchedulerLogs() {
  if (!refreshSchedulerLastResults.value.length) {
    toast.info('最近一次自动刷新没有可显示的逐条日志')
    return
  }
  showRefreshSettingsModal.value = false
  openRefreshLogs(refreshSchedulerLastResults.value, '自动刷新 · 最近一次运行')
}

async function loadRefreshRuntime(showError = true) {
  try {
    applyRefreshRuntime(await credentialRefreshApi.getRefreshSettings())
  } catch (error) {
    if (showError) toast.error(`读取自动刷新设置失败：${errorMessage(error)}`)
  }
}

async function openRefreshSettingsModal() {
  if (refreshBusy.value) return
  showRefreshSettingsModal.value = true
  await loadRefreshRuntime()
}

function closeRefreshSettingsModal() {
  if (refreshSettingsSaving.value || refreshSchedulerRunning.value) return
  showRefreshSettingsModal.value = false
}

async function saveRefreshSettings() {
  const payload: CredentialRefreshSettingsPatch = {
    enabled: Boolean(refreshForm.enabled),
    interval_minutes: Math.trunc(Number(refreshForm.interval_minutes)),
    threshold_minutes: Math.trunc(Number(refreshForm.threshold_minutes)),
    concurrency: Math.trunc(Number(refreshForm.concurrency)),
    auto_create: Boolean(refreshForm.auto_create),
    mode: refreshForm.mode,
  }
  refreshSettingsSaving.value = true
  try {
    const status = await credentialRefreshApi.updateRefreshSettings(payload)
    applyRefreshRuntime(status)
    toast.success('自动刷新设置已保存')
  } catch (error) {
    toast.error(`保存失败：${errorMessage(error)}`)
  } finally {
    refreshSettingsSaving.value = false
  }
}

async function runAutomaticRefreshNow() {
  if (refreshSchedulerRunning.value) return
  refreshSchedulerRunning.value = true
  try {
    const result = await credentialRefreshApi.runRefreshScheduler(true)
    if (result.status === 'no_due') {
      toast.info('没有 AT 即将到期或已过期的已入池凭据')
    } else if (result.status === 'failed' || result.failed > 0) {
      toast.warning(`自动刷新：成功 ${result.success}，失败 ${result.failed}，跳过 ${result.skipped}`)
    } else {
      toast.success(`自动刷新完成：成功 ${result.success}，跳过 ${result.skipped}`)
    }
    const firstFailure = result.results.find(item => item.status === 'failed')
    if (firstFailure) toast.error(`${firstFailure.email || firstFailure.id}：${firstFailure.message}`)
    await loadRefreshRuntime(false)
    await loadData(true)
    if (result.results.length) {
      showRefreshSettingsModal.value = false
      openRefreshLogs(result.results, '手动触发自动刷新扫描')
    }
  } catch (error) {
    toast.error(`自动刷新失败：${errorMessage(error)}`)
  } finally {
    refreshSchedulerRunning.value = false
  }
}

</script>
