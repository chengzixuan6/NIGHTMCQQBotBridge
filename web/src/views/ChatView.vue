<template>
  <div class="chat-page">
    <!-- ======================= 左：会话列表 ======================= -->
    <aside class="conv-panel card">
      <div class="conv-head">
        <el-input v-model="search" placeholder="搜索群名 / 群号 / 昵称 / QQ / openid" clearable size="small" :prefix-icon="Search" />
        <el-radio-group v-model="typeFilter" size="small" class="type-filter">
          <el-radio-button value="">全部 {{ convs.length }}</el-radio-button>
          <el-radio-button value="group">群聊 {{ groupCount }}</el-radio-button>
          <el-radio-button value="private">私聊 {{ privateCount }}</el-radio-button>
        </el-radio-group>
      </div>
      <div class="conv-list" v-loading="convLoading">
        <div v-if="!convLoading && !filteredConvs.length" class="empty-tip">
          暂无可对话的会话<br /><span class="small">只会列出已确认映射的群 / 用户，请先在「映射管理」绑定真实群号 / QQ 号</span>
        </div>
        <div
          v-for="c in filteredConvs"
          :key="c.key"
          class="conv-item"
          :class="{ active: active && active.key === c.key }"
          @click="selectConv(c)"
        >
          <div class="conv-avatar" :style="{ background: avatarColor(c) }">{{ avatarText(c) }}</div>
          <div class="conv-main">
            <div class="conv-top">
              <span class="conv-title ellipsis">{{ c.title }}</span>
              <span class="conv-time">{{ shortTime(c.last_ts || c.last_seen_at || 0) }}</span>
            </div>
            <div class="conv-sub">
              <el-tag size="small" effect="plain" :type="c.type === 'group' ? 'primary' : 'success'" class="conv-tag">{{ c.type === 'group' ? '群' : '私聊' }}</el-tag>
              <span class="ellipsis conv-last" :class="{ failed: c.last_status === 'failed' }">
                {{ c.last_text || (c.type === 'group' ? `群号 ${c.id} · ${c.member_count || 0} 人` : `QQ ${c.id}`) }}
              </span>
            </div>
          </div>
          <span v-if="unread[c.key]" class="unread-badge">{{ unread[c.key] > 99 ? '99+' : unread[c.key] }}</span>
        </div>
      </div>
      <div class="conv-foot">
        <el-button size="small" text @click="loadConversations"><el-icon><Refresh /></el-icon>&nbsp;刷新</el-button>
        <span class="small muted">{{ filteredConvs.length }} 个会话</span>
        <el-button size="small" text @click="router.push('/mappings')">映射管理</el-button>
      </div>
    </aside>

    <!-- ======================= 中：对话窗口 ======================= -->
    <section class="chat-panel card">
      <template v-if="active">
        <div class="chat-header">
          <div class="chat-avatar" :style="{ background: avatarColor(active) }">{{ avatarText(active) }}</div>
          <div class="chat-title-wrap">
            <div class="chat-title">
              <span class="ellipsis">{{ active.title }}</span>
              <el-tag v-if="active.type === 'group'" size="small" effect="light" type="primary">官方群</el-tag>
              <el-tag v-else size="small" effect="light" type="success">私聊</el-tag>
              <el-tag size="small" effect="plain" type="info" class="mono">{{ active.type === 'group' ? active.id : 'QQ ' + active.id }}</el-tag>
              <el-tag v-if="active.type === 'group' && active.bot_is_admin === true" size="small" type="warning" effect="light">机器人是管理员</el-tag>
              <el-tag v-if="active.type === 'group' && active.bot_is_admin === false" size="small" type="info" effect="plain">机器人是普通成员</el-tag>
            </div>
            <div class="chat-sub small muted">
              <template v-if="active.type === 'group'">
                openid: <span class="mono">{{ active.group_openid }}</span> · 成员 {{ detail?.members?.length || active.member_count || '—' }}
              </template>
              <template v-else>
                openid: <span class="mono">{{ active.openids?.[0]?.openid || '—' }}</span>
                <span v-if="!active.has_user_openid" class="warn-text">（无 user_openid 映射，官方单聊可能无法发送）</span>
              </template>
            </div>
          </div>
          <div class="chat-header-actions">
            <span class="pill hide-sm" :title="'官方机器人' + (officialOnline ? '在线' : '离线')"><span class="dot" :class="officialOnline ? 'ok' : 'bad'"></span>官方</span>
            <span class="pill hide-sm" :title="'野机' + (onebotOnline ? '在线' : '离线')"><span class="dot" :class="onebotOnline ? 'ok' : 'bad'"></span>野机</span>
            <el-button size="small" @click="openDrawer(active.type === 'group' ? 'info' : 'contact')"><el-icon><InfoFilled /></el-icon>&nbsp;{{ active.type === 'group' ? '群详情' : '联系人' }}</el-button>
            <el-button v-if="active.type === 'group'" size="small" @click="openDrawer('members')"><el-icon><User /></el-icon>&nbsp;成员{{ detail?.members?.length ? '（' + detail.members.length + '）' : '' }}</el-button>
            <el-tooltip content="刷新官方群资料 / 野机成员 / 公告">
              <el-button size="small" :loading="refreshing" @click="refreshConv"><el-icon><Refresh /></el-icon></el-button>
            </el-tooltip>
            <el-dropdown trigger="click" @command="onHeaderCommand">
              <el-button size="small"><el-icon><MoreFilled /></el-icon></el-button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item command="copy_id"><el-icon><CopyDocument /></el-icon>复制{{ active.type === 'group' ? '群号' : 'QQ 号' }}</el-dropdown-item>
                  <el-dropdown-item command="copy_openid"><el-icon><CopyDocument /></el-icon>复制 openid</el-dropdown-item>
                  <el-dropdown-item command="mapping" divided><el-icon><Collection /></el-icon>去映射管理</el-dropdown-item>
                  <el-dropdown-item command="reload"><el-icon><Refresh /></el-icon>重新加载历史消息</el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
          </div>
        </div>

        <div ref="msgListRef" class="msg-list" @scroll="onMsgScroll">
          <div v-if="hasMore" class="load-more">
            <el-button size="small" text :loading="loadingMore" @click="loadMore">加载更早的消息</el-button>
          </div>
          <div v-if="!loadingHistory && !messages.length" class="empty-tip">
            暂无消息记录，在下方输入内容开始对话吧。<br />
            <span class="small">记录来自 messages 表（保留 {{ config?.policy?.message_retention_days || 7 }} 天）；实时新消息会通过 WebSocket 自动追加。</span><br />
            <span class="small">官方平台默认只推送 @机器人 的消息；要记录群里全部消息，需群主在手机 QQ 的群机器人设置中开启「接收全部群消息」，并保持野机在线。官方没有历史消息查询接口，本页只能显示机器人实际收到过的消息。</span>
          </div>
          <template v-for="(m, idx) in messages" :key="m.id">
            <div v-if="showDateDivider(idx)" class="date-divider"><span>{{ dateLabel(m.ts) }}</span></div>

            <!-- 系统提示（掉线提示等 notice 记录） -->
            <div v-if="m.direction === 'notice'" class="notice-row">
              <span class="notice-text">
                <el-tag size="small" :type="m.status === 'failed' ? 'danger' : 'info'" effect="plain">系统</el-tag>
                {{ m.status === 'failed' ? '掉线提示未发出' : '掉线提示已发送' }}{{ m.mode && m.mode !== 'none' ? '（' + modeLabelText(m.mode) + '）' : '' }}：{{ m.text }}
                <span v-if="m.error" class="err-text">（{{ shortText(m.error, 70) }}）</span>
              </span>
            </div>
            <!-- 出站（机器人 / 管理员） -->
            <div v-else-if="m.direction === 'outbound'" class="msg-row out">
              <div class="msg-bubble-wrap">
                <div class="msg-meta">
                  <el-tag size="small" effect="light" :type="modeTagType(m)">{{ modeLabel(m) }}</el-tag>
                  <el-tag v-if="m.status === 'failed'" size="small" type="danger" effect="light">发送失败</el-tag>
                  <span class="small muted">{{ m.source === 'onebot' ? '经野机' : '官方机器人' }}</span>
                </div>
                <div class="msg-bubble out" :class="{ failed: m.status === 'failed' }">
                  <template v-for="(seg, i) in segsOf(m)" :key="i">
                    <span v-if="seg.type === 'text'" class="seg-text">{{ seg.data?.text }}</span>
                    <span v-else-if="seg.type === 'at'" class="seg-at">@{{ atName(seg.data?.qq) }}</span>
                    <span v-else-if="seg.type === 'image'" class="seg-image">
                      <el-image v-if="imgSrc(seg)" :src="imgSrc(seg)" :preview-src-list="[imgSrc(seg)]" fit="cover" class="bubble-img" preview-teleported />
                      <span v-else class="seg-other">[图片]</span>
                    </span>
                    <span v-else-if="seg.type === 'face'" class="seg-other">[表情]</span>
                    <a v-else-if="seg.data?.url" class="seg-link" :href="seg.data.url" target="_blank" rel="noreferrer">[{{ segLabel(seg.type) }}] {{ shortText(seg.data.url, 40) }}</a>
                    <span v-else class="seg-other">[{{ segLabel(seg.type) }}]</span>
                  </template>
                </div>
                <div class="msg-time small muted">
                  {{ fmtClock(m.ts) }} · <span class="mono">#{{ m.id }}</span>
                  <span v-if="m.error" class="err-text" :title="m.error"> · {{ shortText(m.error, 70) }}</span>
                </div>
              </div>
              <div class="msg-avatar bot" :style="{ background: avatarColor({ id: 1, title: 'bot' }) }">机</div>
            </div>

            <!-- 入站（群成员 / 好友） -->
            <div v-else class="msg-row in">
              <div class="msg-avatar" :style="{ background: avatarColor({ id: m.sender?.user_id || m.user_id || 0 }) }">{{ senderInitial(m) }}</div>
              <div class="msg-bubble-wrap">
                <div class="msg-meta">
                  <span class="msg-sender">{{ m.sender?.card || m.sender?.nickname || ('用户 ' + (m.sender?.user_id || m.user_id || '?')) }}</span>
                  <span v-if="m.sender?.user_id" class="small muted mono">{{ m.sender.user_id }}</span>
                  <el-tag v-if="m.sender?.role === 'owner'" size="small" type="danger" effect="light">群主</el-tag>
                  <el-tag v-else-if="m.sender?.role === 'admin'" size="small" type="warning" effect="light">管理员</el-tag>
                  <el-tag size="small" effect="plain" type="info">{{ m.source === 'official' ? '官方' : '野机' }}</el-tag>
                </div>
                <div class="msg-bubble in">
                  <template v-for="(seg, i) in segsOf(m)" :key="i">
                    <span v-if="seg.type === 'text'" class="seg-text">{{ seg.data?.text }}</span>
                    <span v-else-if="seg.type === 'at'" class="seg-at">@{{ atName(seg.data?.qq) }}</span>
                    <span v-else-if="seg.type === 'image'" class="seg-image">
                      <el-image v-if="imgSrc(seg)" :src="imgSrc(seg)" :preview-src-list="[imgSrc(seg)]" fit="cover" class="bubble-img" preview-teleported />
                      <span v-else class="seg-other">[图片]</span>
                    </span>
                    <span v-else-if="seg.type === 'face'" class="seg-other">[表情]</span>
                    <a v-else-if="seg.data?.url" class="seg-link" :href="seg.data.url" target="_blank" rel="noreferrer">[{{ segLabel(seg.type) }}] {{ shortText(seg.data.url, 40) }}</a>
                    <span v-else class="seg-other">[{{ segLabel(seg.type) }}]</span>
                  </template>
                </div>
                <div class="msg-time small muted">
                  {{ fmtClock(m.ts) }}
                  <el-button text size="small" @click="quoteText(m)">引用</el-button>
                  <el-button v-if="m.official_msg_id" text size="small" @click="setReply(m)">回复</el-button>
                  <el-button text size="small" v-if="m.sender?.user_id" @click="copy(String(m.sender.user_id))">复制 QQ</el-button>
                </div>
              </div>
            </div>
          </template>
          <div ref="bottomAnchor"></div>
        </div>

        <!-- ======================= 输入区 ======================= -->
        <div class="composer">
          <div v-if="atList.length || pendingImages.length || quoted" class="chip-row">
            <el-tag v-if="replyTarget" type="primary" effect="light" closable @close="replyTarget = null">回复 {{ replyTarget.label }}</el-tag>
            <el-tag v-if="quoted" type="info" effect="light" closable @close="quoted = null">引用：{{ shortText(quoted, 24) }}</el-tag>
            <el-tag v-for="(a, i) in atList" :key="'at' + a" type="primary" effect="light" closable @close="atList.splice(i, 1)">@{{ atName(a) }}</el-tag>
            <div v-for="(img, i) in pendingImages" :key="'img' + i" class="img-chip" :title="img.name || '图片'">
              <img :src="img.preview" alt="" />
              <span class="img-remove" @click="pendingImages.splice(i, 1)"><el-icon><Close /></el-icon></span>
            </div>
          </div>

          <div class="composer-tools">
            <!-- 表情 -->
            <el-popover placement="top-start" :width="252" trigger="click">
              <template #reference><el-button size="small" text title="表情"><el-icon :size="17"><Star /></el-icon></el-button></template>
              <div class="emoji-grid">
                <span v-for="e in EMOJIS" :key="e" class="emoji-item" @click="draft += e">{{ e }}</span>
              </div>
            </el-popover>

            <!-- @ 成员 -->
            <el-popover v-model:visible="mentionPop" placement="top-start" :width="280" trigger="click">
              <template #reference>
                <el-button size="small" text title="提及成员" :disabled="active.type !== 'group'"><span class="at-btn">@</span></el-button>
              </template>
              <div>
                <div class="pop-head">
                  <span>提及群成员（{{ detail?.members?.length || 0 }}）</span>
                  <el-button size="small" text type="primary" @click="addMention('all')">@全体成员</el-button>
                </div>
                <el-input v-model="memberSearch" size="small" placeholder="搜索昵称 / 名片 / QQ" clearable style="margin-bottom: 6px" />
                <div class="member-pick-list">
                  <div v-if="!filteredMembers.length" class="empty-tip small" style="padding: 12px">暂无成员数据。先点右上角「成员 → 刷新」，或等野机目录拉取完成。</div>
                  <div v-for="m in filteredMembers" :key="m.user_id" class="member-pick" @click="addMention(String(m.user_id))">
                    <span class="pick-name ellipsis">{{ m.card || m.nickname || m.user_id }}</span>
                    <span class="small muted mono">{{ m.user_id }}</span>
                    <el-tag v-if="m.role === 'owner'" size="small" type="danger" effect="light">群主</el-tag>
                    <el-tag v-else-if="m.role === 'admin'" size="small" type="warning" effect="light">管理</el-tag>
                  </div>
                </div>
              </div>
            </el-popover>

            <!-- 图片 -->
            <el-tooltip content="发送图片（选择文件 / Ctrl+V 粘贴 / 图片链接；官方直传上限 5MB）" placement="top">
              <el-button size="small" text title="图片" @click="pickImage"><el-icon :size="17"><Picture /></el-icon></el-button>
            </el-tooltip>
            <el-tooltip content="添加图片链接" placement="top">
              <el-button size="small" text @click="addImageUrl"><el-icon :size="17"><Link /></el-icon></el-button>
            </el-tooltip>

            <!-- 常用语 -->
            <el-popover placement="top-start" :width="300" trigger="click">
              <template #reference><el-button size="small" text title="常用语"><el-icon :size="17"><ChatLineSquare /></el-icon></el-button></template>
              <div>
                <div class="pop-head"><span>常用语（保存在本浏览器）</span></div>
                <div class="phrase-list">
                  <div v-if="!phrases.length" class="empty-tip small" style="padding: 8px">暂无常用语</div>
                  <div v-for="(p, i) in phrases" :key="i" class="phrase-item">
                    <span class="ellipsis phrase-text" @click="draft += p" :title="p">{{ p }}</span>
                    <el-button size="small" text type="danger" @click="phrases.splice(i, 1); savePhrases()"><el-icon><Delete /></el-icon></el-button>
                  </div>
                </div>
                <div class="toolbar" style="margin-top: 6px">
                  <el-input v-model="newPhrase" size="small" placeholder="新增常用语后回车" style="flex: 1" @keyup.enter="addPhrase" />
                  <el-button size="small" @click="addPhrase">添加</el-button>
                </div>
              </div>
            </el-popover>

            <!-- 高级：markdown / 按钮 / 渠道 -->
            <el-popover v-model:visible="advPop" placement="top-start" :width="380" trigger="click">
              <template #reference>
                <el-button size="small" text :type="useMarkdown || keyboardJson.trim() || viaMode === 'onebot' ? 'primary' : ''" title="高级"><el-icon :size="17"><MagicStick /></el-icon></el-button>
              </template>
              <div>
                <div class="pop-head"><span>高级发送选项</span></div>
                <div class="adv-row">
                  <span>发送渠道</span>
                  <el-radio-group v-model="viaMode" size="small">
                    <el-radio-button value="auto">自动（官方优先/按配置回退野机）</el-radio-button>
                    <el-radio-button value="onebot">仅经野机</el-radio-button>
                  </el-radio-group>
                </div>
                <div class="adv-row">
                  <span>以 Markdown 发送（msg_type=2）</span>
                  <el-switch v-model="useMarkdown" size="small" :disabled="active.type !== 'group'" />
                </div>
                <div class="form-tip" v-if="active.type !== 'group'">官方单聊不支持 Markdown 消息（仅群聊可发）。</div>
                <div class="adv-row" style="flex-direction: column; align-items: stretch; gap: 4px; margin-top: 8px">
                  <span>按钮 keyboard（JSON，可选，随文本消息一起发送）</span>
                  <el-input v-model="keyboardJson" type="textarea" :autosize="{ minRows: 3, maxRows: 8 }" class="mono-input" placeholder='{"content":{"rows":[{"buttons":[{"id":"btn1","render_data":{"label":"按钮","visited_label":"已点击","style":1},"action":{"type":2,"permission":{"type":2},"data":"/cmd ","enter":false,"unsupport_tips":"不支持"}}]}]}}' />
                  <div v-if="keyboardError" class="err-text small">{{ keyboardError }}</div>
                  <div class="form-tip">指令按钮（action.type=2）点击后客户端输入「@机器人 data」，管理员补全后发送，会以 GROUP_AT_MESSAGE_CREATE 回到桥接并转发给下游。</div>
                </div>
              </div>
            </el-popover>

            <div style="flex: 1"></div>
            <span class="small muted">Enter 发送 · Shift+Enter 换行 · 支持粘贴图片</span>
          </div>

          <div class="composer-main">
            <el-input
              ref="inputRef"
              v-model="draft"
              type="textarea"
              :autosize="{ minRows: 2, maxRows: 6 }"
              resize="none"
              :placeholder="active.type === 'group' ? '输入群消息，Enter 发送，Shift+Enter 换行…' : '输入私聊消息，Enter 发送，Shift+Enter 换行…'"
              @keydown="onKeydown"
              @paste="onPaste"
            />
            <div class="send-col">
              <el-button type="primary" :loading="sending" :disabled="!canSend" @click="send">
                <el-icon><Promotion /></el-icon>&nbsp;发送
              </el-button>
              <span v-if="viaMode === 'onebot'" class="small warn-text">经野机</span>
              <span v-else-if="useMarkdown" class="small muted">Markdown</span>
            </div>
          </div>
        </div>
      </template>

      <div v-else class="chat-empty">
        <el-icon :size="46"><ChatLineRound /></el-icon>
        <div class="empty-title">从一个群聊或私聊开始在线对话</div>
        <div class="small muted" style="max-width: 460px; line-height: 1.8">
          消息会实时接收并展示（官方 + 野机去重后的群消息与私聊）。发送默认由官方机器人代发：被动回复优先 → 主动消息 → 按配置回退野机；管理员在面板发消息不受「只读模式」限制。
          支持文本、@成员、图片（本地上传 / 粘贴 / 链接）、Markdown 与按钮 keyboard、常用语、群详情 / 成员管理（禁言、踢人、改名片，经野机执行）、群公告。
        </div>
      </div>
    </section>

    <!-- ======================= 右：详情 / 成员 / 公告 抽屉 ======================= -->
    <el-drawer v-model="drawer.visible" :title="drawerTitle" size="560px" destroy-on-close>
      <el-tabs v-model="drawer.tab" v-if="active">
        <!-- 群资料 -->
        <el-tab-pane v-if="active.type === 'group'" label="群资料" name="info">
          <div v-loading="drawer.loading">
            <template v-if="detail && detail.group">
              <div class="info-grid">
                <div class="info-item"><span>真实群号</span><b class="mono">{{ detail.group.group_id }}</b></div>
                <div class="info-item"><span>官方群 openid</span><b class="mono small break">{{ detail.group.group_openid }}</b></div>
                <div class="info-item"><span>映射状态</span><b><el-tag size="small" :type="detail.group.status === 'confirmed' ? 'success' : 'info'" effect="light">{{ detail.group.status }}</el-tag></b></div>
                <div class="info-item"><span>虚拟 ID（别名）</span><b class="mono">{{ detail.group.virtual_id }}</b></div>
                <div class="info-item"><span>来源 / 置信度</span><b>{{ detail.group.source }} / {{ Math.round((detail.group.confidence || 0) * 100) }}%</b></div>
                <div class="info-item"><span>累计群名</span><b>{{ detail.group.group_name || '—' }}</b></div>
              </div>

              <div class="sub-title">官方资料（/v2/groups/{"{openid}"}/info 与 /bot_state）</div>
              <div class="info-grid">
                <div class="info-item"><span>官方群名</span><b>{{ detail.official?.group_name || '—' }}</b></div>
                <div class="info-item"><span>官方成员数</span><b>{{ detail.official?.member_count ?? '—' }}</b></div>
                <div class="info-item"><span>入群时间</span><b>{{ detail.official?.joined_at ? fmtTime(typeof detail.official.joined_at === 'number' ? detail.official.joined_at : Date.parse(detail.official.joined_at) / 1000) : '—' }}</b></div>
                <div class="info-item"><span>机器人是否管理员</span><b>{{ detail.official?.bot_is_admin === true ? '是' : detail.official?.bot_is_admin === false ? '否' : '未知' }}</b></div>
                <div class="info-item"><span>管理员权限</span><b class="small break">{{ detail.official?.admin_permissions ? prettyJson(detail.official.admin_permissions) : '—' }}</b></div>
              </div>

              <div class="sub-title">野机资料（OneBot get_group_info / get_group_member_list）</div>
              <div class="info-grid">
                <div class="info-item"><span>野机群名</span><b>{{ detail.wild?.group_name || '—' }}</b></div>
                <div class="info-item"><span>野机成员数</span><b>{{ detail.wild?.member_count ?? '—' }}</b></div>
                <div class="info-item"><span>群主 QQ</span><b class="mono">{{ detail.wild?.owner_id || '—' }}</b></div>
                <div class="info-item"><span>目录更新时间</span><b>{{ detail.wild?.updated_at ? fmtTime(detail.wild.updated_at) : '—' }}</b></div>
                <div class="info-item"><span>成员数据来源</span><b>{{ detail.members_source === 'wild' ? '野机目录' : detail.members_source === 'user_map' ? '用户映射（野机目录为空时回退）' : '无' }}</b></div>
              </div>

              <div class="drawer-actions">
                <el-button type="primary" :loading="refreshing" @click="refreshConv"><el-icon><Refresh /></el-icon>&nbsp;刷新官方资料 + 野机成员</el-button>
                <el-button @click="router.push('/mappings')">映射管理</el-button>
              </div>
            </template>
            <div v-else class="empty-tip">暂无群资料</div>
          </div>
        </el-tab-pane>

        <!-- 群成员 -->
        <el-tab-pane v-if="active.type === 'group'" label="成员管理" name="members">
          <el-alert v-if="!onebotOnline" type="warning" :closable="false" show-icon style="margin-bottom: 10px"
            title="野机不在线：禁言 / 踢人 / 改名片等群管理动作通过野机 OneBot 接口执行，需要上联在线。仍可查看成员列表。" />
          <div class="toolbar" style="margin-bottom: 10px">
            <el-input v-model="memberSearch" size="small" placeholder="搜索昵称 / 名片 / QQ" clearable style="width: 200px" :prefix-icon="Search" />
            <div style="flex: 1"></div>
            <el-button size="small" :loading="refreshing" @click="refreshConv"><el-icon><Refresh /></el-icon>&nbsp;从野机刷新成员</el-button>
          </div>
          <el-table :data="filteredMembers" size="small" v-loading="drawer.loading" max-height="calc(100vh - 260px)">
            <el-table-column label="成员" min-width="160">
              <template #default="{ row }">
                <div class="member-cell">
                  <span class="mini-avatar" :style="{ background: avatarColor({ id: row.user_id }) }">{{ (row.card || row.nickname || '?').slice(0, 1) }}</span>
                  <div class="member-names">
                    <div class="ellipsis">{{ row.card || row.nickname || '（无昵称）' }}</div>
                    <div class="small muted ellipsis" v-if="row.card && row.nickname && row.card !== row.nickname">{{ row.nickname }}</div>
                  </div>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="QQ 号" width="112">
              <template #default="{ row }"><span class="mono small">{{ row.user_id }}</span></template>
            </el-table-column>
            <el-table-column label="角色" width="72">
              <template #default="{ row }">
                <el-tag size="small" :type="row.role === 'owner' ? 'danger' : row.role === 'admin' ? 'warning' : 'info'" effect="light">{{ roleLabel(row.role) }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="官方映射" width="84">
              <template #default="{ row }">
                <el-tag v-if="row.bound" size="small" type="success" effect="light">已绑定</el-tag>
                <span v-else class="small muted">—</span>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="110" fixed="right">
              <template #default="{ row }">
                <el-dropdown trigger="click" @command="(cmd: string) => onMemberCommand(row, cmd)" :disabled="!onebotOnline">
                  <el-button size="small" text type="primary" :disabled="!onebotOnline">管理<el-icon><ArrowDown /></el-icon></el-button>
                  <template #dropdown>
                    <el-dropdown-menu>
                      <el-dropdown-item command="ban:600">禁言 10 分钟</el-dropdown-item>
                      <el-dropdown-item command="ban:3600">禁言 1 小时</el-dropdown-item>
                      <el-dropdown-item command="ban:86400">禁言 1 天</el-dropdown-item>
                      <el-dropdown-item command="ban:0">解除禁言</el-dropdown-item>
                      <el-dropdown-item command="set_card" divided>设置群名片…</el-dropdown-item>
                      <el-dropdown-item command="copy_qq">复制 QQ 号</el-dropdown-item>
                      <el-dropdown-item command="kick" divided><span style="color: var(--bad)">移出本群…</span></el-dropdown-item>
                    </el-dropdown-menu>
                  </template>
                </el-dropdown>
              </template>
            </el-table-column>
            <template #empty><div class="empty-tip">暂无成员数据。点击「从野机刷新成员」从野机 get_group_member_list 拉取。</div></template>
          </el-table>
        </el-tab-pane>

        <!-- 群公告 -->
        <el-tab-pane v-if="active.type === 'group'" label="群公告" name="announces">
          <div class="toolbar" style="margin-bottom: 10px">
            <el-button size="small" type="primary" :loading="annLoading" @click="loadAnnounces"><el-icon><Refresh /></el-icon>&nbsp;获取群公告 / 入群须知</el-button>
            <span class="small muted">来自官方 /v2/groups/{"{openid}"}/announces</span>
          </div>
          <el-alert v-if="annError" type="warning" :closable="false" show-icon :title="annError" style="margin-bottom: 10px" />
          <div v-if="annLoaded && !annError">
            <div v-if="!annItems.length" class="empty-tip">该群暂无公告 / 入群须知（或机器人无权限读取）</div>
            <div v-for="(a, i) in annItems" :key="i" class="ann-card">
              <pre class="code-block" style="max-height: 200px">{{ prettyJson(a) }}</pre>
            </div>
          </div>
          <div v-else-if="!annLoaded" class="empty-tip">点击上方按钮获取群公告</div>
        </el-tab-pane>

        <!-- 联系人 -->
        <el-tab-pane v-if="active.type === 'private'" label="联系人资料" name="contact">
          <div v-loading="drawer.loading">
            <template v-if="pdetail">
              <div class="info-grid">
                <div class="info-item"><span>QQ 号</span><b class="mono">{{ pdetail.qq_id }}</b></div>
                <div class="info-item"><span>好友关系</span><b>{{ pdetail.friend ? (pdetail.friend.remark ? '好友（备注：' + pdetail.friend.remark + '）' : '好友') : '未在野机好友列表中' }}</b></div>
                <div class="info-item"><span>有 user_openid 映射</span><b>{{ pdetail.has_user_openid ? '是（官方单聊可用）' : '否（仅 member_openid，官方单聊可能失败）' }}</b></div>
              </div>
              <div class="sub-title">openid 映射（{{ pdetail.users.length }}）</div>
              <div v-for="u in pdetail.users" :key="u.openid" class="map-card">
                <div class="map-head">
                  <el-tag size="small" :type="u.openid_type === 'user_openid' ? 'success' : 'info'" effect="light">{{ u.openid_type === 'user_openid' ? '单聊 user_openid' : '群成员 member_openid' }}</el-tag>
                  <span class="mono small ellipsis" :title="u.openid">{{ u.openid }}</span>
                  <el-button size="small" text @click="copy(u.openid)"><el-icon><CopyDocument /></el-icon></el-button>
                </div>
                <div class="small muted">
                  昵称：{{ u.nickname || '—' }} · 名片：{{ u.card || '—' }} · 角色：{{ roleLabel(u.role) }}<br />
                  来源：{{ u.source }} · 置信度 {{ Math.round((u.confidence || 0) * 100) }}% · 最近活跃：{{ u.last_seen_at ? fmtTime(u.last_seen_at) : '—' }}
                </div>
              </div>
              <div class="sub-title">出现过的群（{{ pdetail.groups.length }}）</div>
              <div v-if="!pdetail.groups.length" class="empty-tip">—</div>
              <div v-for="g in pdetail.groups" :key="g.group_openid || g.group_id" class="map-card" :class="{ clickable: g.bound }" @click="g.bound && switchToGroup(g)">
                <div class="map-head">
                  <b>{{ g.group_name || g.group_openid }}</b>
                  <el-tag v-if="g.bound" size="small" type="success" effect="light">已绑定 {{ g.group_id }}</el-tag>
                  <el-tag v-else size="small" type="info" effect="plain">未绑定</el-tag>
                </div>
                <div class="small muted">{{ g.ts ? fmtTime(g.ts) : '' }}</div>
              </div>
              <div class="drawer-actions">
                <el-button type="primary" @click="drawer.visible = false">关闭并发送消息</el-button>
                <el-button @click="router.push('/mappings')">映射管理</el-button>
              </div>
            </template>
            <div v-else class="empty-tip">暂无联系人资料</div>
          </div>
        </el-tab-pane>
      </el-tabs>
    </el-drawer>

    <input ref="fileInput" type="file" accept="image/*" multiple style="display: none" @change="onFilesPicked" />
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Search } from '@element-plus/icons-vue'
import { api } from '../api'
import { useConfigStore } from '../stores/config'
import { useStatusStore } from '../stores/status'
import { copyText, debounce, fmtClock, fmtTime, prettyJson, roleLabel, shortText } from '../utils'

const router = useRouter()
const statusStore = useStatusStore()
const configStore = useConfigStore()
const config = computed(() => configStore.config)

// ---------------- 基础状态 ----------------
const convs = ref<any[]>([])
const convLoading = ref(false)
const search = ref('')
const typeFilter = ref('')
const active = ref<any>(null)
const unread = reactive<Record<string, number>>({})
const messages = ref<any[]>([])
const hasMore = ref(false)
const oldestId = ref(0)
const loadingHistory = ref(false)
const loadingMore = ref(false)
const sending = ref(false)
const draft = ref('')
const atList = ref<string[]>([])
const pendingImages = ref<{ preview: string; data: string; name?: string }[]>([])
const quoted = ref('')
const replyTarget = ref<{ id: string; label: string } | null>(null)
const msgListRef = ref<HTMLDivElement | null>(null)
const bottomAnchor = ref<HTMLDivElement | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)
const inputRef = ref<any>(null)
const memberSearch = ref('')
const refreshing = ref(false)
const viaMode = ref<'auto' | 'onebot'>('auto')
const useMarkdown = ref(false)
const keyboardJson = ref('')
const advPop = ref(false)
const mentionPop = ref(false)
const nearBottom = ref(true)

const detail = ref<any>(null)
const pdetail = ref<any>(null)
const drawer = reactive({ visible: false, tab: 'info', loading: false })
const annLoading = ref(false)
const annLoaded = ref(false)
const annError = ref('')
const annItems = ref<any[]>([])

const EMOJIS = ['😀', '😁', '😂', '🤣', '😊', '😍', '🤔', '😅', '😭', '😡', '👍', '👌', '🙏', '🤝', '👏', '🎉', '❤️', '🔥', '👀', '✅', '❌', '⚠️', '🌹', '🍉', '☕', '🤖', '💡', '📌']

const phrases = ref<string[]>([])
const newPhrase = ref('')

const status = computed(() => statusStore.status || {})
const officialOnline = computed(() => !!status.value.health?.official_online)
const onebotOnline = computed(() => !!status.value.health?.onebot_online)

// ---------------- 会话列表 ----------------
const groupCount = computed(() => convs.value.filter((c) => c.type === 'group').length)
const privateCount = computed(() => convs.value.filter((c) => c.type === 'private').length)
const filteredConvs = computed(() => {
  const kw = search.value.trim().toLowerCase()
  return convs.value.filter((c) => {
    if (typeFilter.value && c.type !== typeFilter.value) return false
    if (!kw) return true
    const hay = [c.title, c.id, c.group_openid, c.card, ...(c.openids || []).map((o: any) => o.openid)].join(' ').toLowerCase()
    return hay.includes(kw)
  })
})

async function loadConversations() {
  convLoading.value = true
  try {
    const r = await api('/chat/conversations')
    convs.value = r.items || []
    if (active.value) {
      const again = convs.value.find((c) => c.key === active.value.key)
      if (again) active.value = again
    }
  } catch (e: any) {
    ElMessage.error(e?.message || '加载会话列表失败')
  } finally {
    convLoading.value = false
  }
}

function selectConv(c: any) {
  active.value = c
  unread[c.key] = 0
  drawer.visible = false
  detail.value = null
  pdetail.value = null
  annLoaded.value = false
  annItems.value = []
  annError.value = ''
  memberSearch.value = ''
  atList.value = []
  pendingImages.value = []
  quoted.value = ''
  replyTarget.value = null
  keyboardJson.value = ''
  useMarkdown.value = false
  viaMode.value = 'auto'
  loadHistory(true)
  if (c.type === 'group') loadGroupDetail(true)
  else loadPrivateDetail(true)
}

// ---------------- 历史消息 ----------------
function recordToItem(d: any) {
  const extra = d.extra || {}
  return {
    id: d.id, ts: d.created_at || d.ts, direction: d.direction, source: d.source, status: d.status,
    error: d.error || '', text: d.text_summary ?? d.text ?? '', segments: extra.segments || d.segments || null,
    sender: extra.sender || d.sender || null, mode: extra.mode || d.mode || '', label: extra.label || d.label || '',
    message_id: d.onebot_message_id ?? d.message_id ?? null, group_id: d.group_id ?? null, user_id: d.user_id ?? null,
    official_msg_id: extra.official_msg_id || d.official_msg_id || '', sender_openid: d.sender_openid || '',
    scenario: extra.scenario || '',
  }
}

async function loadHistory(reset = true) {
  const c = active.value
  if (!c) return
  if (reset) {
    messages.value = []
    hasMore.value = false
    oldestId.value = 0
    loadingHistory.value = true
  }
  try {
    const r = await api('/chat/history', { query: { chat_type: c.type, target_id: c.id, limit: 50, before_id: reset ? '' : oldestId.value } })
    if (!active.value || active.value.key !== c.key) return
    const items = (r.items || []).map((x: any) => ({ ...x }))
    if (reset) {
      messages.value = items
      await scrollToBottom(false)
    } else {
      messages.value = [...items, ...messages.value]
    }
    hasMore.value = !!r.has_more
    oldestId.value = r.oldest_id || (messages.value.length ? messages.value[0].id : 0)
  } catch (e: any) {
    ElMessage.error(e?.message || '加载历史消息失败')
  } finally {
    loadingHistory.value = false
  }
}

async function loadMore() {
  if (loadingMore.value || !hasMore.value || !active.value) return
  loadingMore.value = true
  const el = msgListRef.value
  const prevHeight = el ? el.scrollHeight : 0
  const prevTop = el ? el.scrollTop : 0
  try {
    await loadHistory(false)
    await nextTick()
    if (msgListRef.value) msgListRef.value.scrollTop = msgListRef.value.scrollHeight - prevHeight + prevTop
  } finally {
    loadingMore.value = false
  }
}

async function scrollToBottom(smooth = true) {
  await nextTick()
  const el = msgListRef.value
  if (!el) return
  el.scrollTo({ top: el.scrollHeight, behavior: smooth ? 'smooth' : 'auto' })
  nearBottom.value = true
}

function onMsgScroll() {
  const el = msgListRef.value
  if (!el) return
  nearBottom.value = el.scrollHeight - el.scrollTop - el.clientHeight < 100
}

// ---------------- 详情 ----------------
async function loadGroupDetail(silent = false) {
  const c = active.value
  if (!c || c.type !== 'group') return
  if (!silent) {
    drawer.loading = true
  }
  try {
    const r = await api('/chat/group/detail', { query: { group_id: c.id } })
    if (!active.value || active.value.key !== c.key) return
    detail.value = r
  } catch (e: any) {
    if (!silent) ElMessage.error(e?.message || '加载群详情失败')
  } finally {
    drawer.loading = false
  }
}

async function loadPrivateDetail(silent = false) {
  const c = active.value
  if (!c || c.type !== 'private') return
  if (!silent) drawer.loading = true
  try {
    const r = await api('/chat/private/detail', { query: { qq_id: c.id } })
    if (!active.value || active.value.key !== c.key) return
    pdetail.value = r
  } catch (e: any) {
    if (!silent) ElMessage.error(e?.message || '加载联系人资料失败')
  } finally {
    drawer.loading = false
  }
}

function openDrawer(tab: string) {
  drawer.tab = tab
  drawer.visible = true
  if (active.value?.type === 'group') {
    if (!detail.value) loadGroupDetail()
    if (tab === 'announces' && !annLoaded.value) loadAnnounces()
  } else if (!pdetail.value) {
    loadPrivateDetail()
  }
}

async function loadAnnounces() {
  if (!active.value || active.value.type !== 'group') return
  annLoading.value = true
  annError.value = ''
  try {
    const r = await api('/chat/group/announces', { query: { group_id: active.value.id } })
    if (r.ok) {
      annLoaded.value = true
      const d = r.data
      if (Array.isArray(d)) annItems.value = d
      else if (d && Array.isArray(d.announcements)) annItems.value = d.announcements
      else annItems.value = d ? [d] : []
    } else {
      annError.value = r.error || '获取群公告失败（可能需要机器人在群内有权限或官方接口不支持）'
      annLoaded.value = true
      annItems.value = []
    }
  } catch (e: any) {
    annError.value = e?.message || '获取群公告失败'
  } finally {
    annLoading.value = false
  }
}

const drawerTitle = computed(() => {
  if (!active.value) return ''
  if (active.value.type === 'group') return `群详情 · ${active.value.title}`
  return `联系人 · ${active.value.title}`
})

// ---------------- 刷新（官方资料 + 野机成员） ----------------
async function refreshConv() {
  const c = active.value
  if (!c) return
  refreshing.value = true
  try {
    if (c.type === 'group') {
      const r = await api('/chat/group/refresh', { method: 'POST', body: { group_id: c.id, official: true, members: true } })
      detail.value = r
      const notes = (r.notes || []).join('；')
      ElMessage.success(notes || '已刷新群资料')
      await loadConversations()
      if (c.key !== active.value?.key) return
    } else {
      await loadPrivateDetail(true)
      await loadConversations()
      ElMessage.success('已刷新联系人资料')
    }
  } catch (e: any) {
    ElMessage.error(e?.message || '刷新失败')
  } finally {
    refreshing.value = false
  }
}

// ---------------- 成员 & 群管理（经野机） ----------------
const filteredMembers = computed(() => {
  const list = detail.value?.members || []
  const kw = memberSearch.value.trim().toLowerCase()
  if (!kw) return list
  return list.filter((m: any) => `${m.nickname} ${m.card} ${m.user_id}`.toLowerCase().includes(kw))
})

async function onMemberCommand(row: any, cmd: string) {
  if (!active.value || active.value.type !== 'group') return
  const who = `${row.card || row.nickname || ''}（${row.user_id}）`
  if (cmd === 'copy_qq') {
    await copy(String(row.user_id))
    return
  }
  if (cmd === 'set_card') {
    let card = ''
    try {
      const r = await ElMessageBox.prompt(`为 ${who} 设置群名片（留空表示清除名片）`, '设置群名片', {
        confirmButtonText: '确定', cancelButtonText: '取消', inputValue: row.card || '', inputValidator: () => true,
      })
      card = (r as any).value ?? ''
    } catch {
      return
    }
    await memberAction(row, { action: 'set_card', card })
    return
  }
  if (cmd.startsWith('ban:')) {
    const duration = parseInt(cmd.split(':')[1], 10)
    const label = duration > 0 ? `禁言 ${duration >= 86400 ? duration / 86400 + ' 天' : duration >= 3600 ? duration / 3600 + ' 小时' : duration / 60 + ' 分钟'}（经野机）` : '解除禁言（经野机）'
    try {
      await ElMessageBox.confirm(`确定要对 ${who} 执行「${label}」吗？`, '群管理确认', { type: 'warning', confirmButtonText: '执行', cancelButtonText: '取消' })
    } catch {
      return
    }
    await memberAction(row, { action: 'ban', duration })
    return
  }
  if (cmd === 'kick') {
    try {
      await ElMessageBox.confirm(`确定要把 ${who} 移出本群吗？（经野机 OneBot set_group_kick，不可撤销）`, '移出本群', {
        type: 'warning', confirmButtonText: '移出', cancelButtonText: '取消', confirmButtonClass: 'el-button--danger',
      })
    } catch {
      return
    }
    await memberAction(row, { action: 'kick' })
  }
}

async function memberAction(row: any, payload: any) {
  const c = active.value
  if (!c) return
  try {
    const r = await api('/chat/group/member_action', { method: 'POST', body: { group_id: c.id, user_id: row.user_id, ...payload } })
    if (r.ok) {
      ElMessage.success(r.message || '操作成功')
      setTimeout(() => loadGroupDetail(true), 400)
    } else {
      ElMessage.error(r.error || r.message || '操作失败')
    }
  } catch (e: any) {
    ElMessage.error(e?.message || '操作失败')
  }
}

// ---------------- 发送 ----------------
const keyboardError = computed(() => {
  const t = keyboardJson.value.trim()
  if (!t) return ''
  try {
    const v = JSON.parse(t)
    if (!v || typeof v !== 'object' || Array.isArray(v)) return 'keyboard 必须为 JSON 对象'
    return ''
  } catch {
    return 'keyboard 不是有效的 JSON'
  }
})

const canSend = computed(() => {
  if (!active.value || sending.value) return false
  if (keyboardError.value) return false
  return !!(draft.value.trim() || pendingImages.value.length)
})

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Enter' && !e.shiftKey && !(e as any).isComposing) {
    e.preventDefault()
    if (canSend.value) send()
  }
}

async function send() {
  const c = active.value
  if (!c || !canSend.value) return
  const segs: any[] = []
  for (const q of atList.value) segs.push({ type: 'at', data: { qq: String(q) } })
  let text = draft.value
  if (quoted.value) {
    text = `「${quoted.value}」\n` + text
  }
  if (text.trim()) segs.push({ type: 'text', data: { text } })
  for (const img of pendingImages.value) {
    const low = img.data.toLowerCase()
    if (low.startsWith('http://') || low.startsWith('https://')) segs.push({ type: 'image', data: { file: img.data, url: img.data } })
    else segs.push({ type: 'image', data: { file: img.data } })
  }
  if (!segs.length) return
  const body: any = { chat_type: c.type, target_id: c.id, segments: segs, via: viaMode.value }
  if (replyTarget.value && viaMode.value !== 'onebot') body.reply_msg_id = replyTarget.value.id
  if (useMarkdown.value && text.trim() && c.type === 'group') body.markdown = text
  if (keyboardJson.value.trim()) body.keyboard = JSON.parse(keyboardJson.value)
  sending.value = true
  try {
    const r = await api('/chat/send', { method: 'POST', body })
    if (r.ok) {
      ElMessage.success('已发送（' + modeLabelText(r.mode) + '）')
      draft.value = ''
      atList.value = []
      pendingImages.value = []
      quoted.value = ''
      replyTarget.value = null
      await loadHistory(true)
    } else {
      ElMessage.error(r.message || '发送失败')
      await loadHistory(true)
    }
  } catch (e: any) {
    ElMessage.error(e?.message || '发送失败')
  } finally {
    sending.value = false
  }
}

// ---------------- 图片 ----------------
function pickImage() {
  if (fileInput.value) {
    fileInput.value.value = ''
    fileInput.value.click()
  }
}

function readFileAsDataUrl(f: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const fr = new FileReader()
    fr.onload = () => resolve(String(fr.result || ''))
    fr.onerror = () => reject(new Error('读取文件失败'))
    fr.readAsDataURL(f)
  })
}

async function addImageFiles(files: File[]) {
  for (const f of files) {
    if (!f.type.startsWith('image/')) continue
    if (f.size > 5 * 1024 * 1024) {
      ElMessage.warning(`图片 ${f.name} 超过 5MB（官方富媒体直传上限），请压缩后再发`)
      continue
    }
    try {
      const data = await readFileAsDataUrl(f)
      pendingImages.value.push({ preview: data, data, name: f.name })
    } catch {
      ElMessage.error(`读取 ${f.name} 失败`)
    }
  }
  if (pendingImages.value.length > 9) {
    ElMessage.warning('一次最多附带 9 张图片')
    pendingImages.value.splice(9)
  }
}

async function onFilesPicked(ev: Event) {
  const input = ev.target as HTMLInputElement
  const files = Array.from(input.files || [])
  await addImageFiles(files)
}

async function onPaste(e: ClipboardEvent) {
  const items = e.clipboardData?.items || []
  const files: File[] = []
  for (const it of items as any) {
    if (it.kind === 'file' && String(it.type).startsWith('image/')) {
      const f = it.getAsFile()
      if (f) files.push(f)
    }
  }
  if (files.length) {
    e.preventDefault()
    await addImageFiles(files)
  }
}

async function addImageUrl() {
  let url = ''
  try {
    const r = await ElMessageBox.prompt('输入图片 URL（http/https，官方机器人服务器需能访问；或直接粘贴 base64:// 数据）', '添加图片链接', {
      confirmButtonText: '添加', cancelButtonText: '取消', inputPlaceholder: 'https://example.com/pic.png',
    })
    url = String((r as any).value || '').trim()
  } catch {
    return
  }
  if (!url) return
  if (url.length > 2000000) {
    ElMessage.warning('数据过长，请改用本地图片上传（≤5MB）')
    return
  }
  pendingImages.value.push({ preview: url, data: url, name: '链接' })
}

// ---------------- 提及 / 常用语 / 其他 ----------------
function addMention(qq: string) {
  if (qq === 'all') {
    if (!atList.value.includes('all')) atList.value.push('all')
  } else if (!atList.value.includes(qq)) {
    atList.value.push(qq)
  }
  mentionPop.value = false
}

function quoteText(m: any) {
  quoted.value = m.text || (m.sender?.nickname || '')
  inputRef.value?.focus?.()
}

function setReply(m: any) {
  if (!m.official_msg_id) return
  const who = m.sender?.card || m.sender?.nickname || '消息'
  replyTarget.value = { id: m.official_msg_id, label: `@${who}：${shortText(m.text || '', 16)}` }
  inputRef.value?.focus?.()
}

function addPhrase() {
  const t = newPhrase.value.trim()
  if (!t) return
  phrases.value.push(t)
  newPhrase.value = ''
  savePhrases()
}

function savePhrases() {
  try {
    localStorage.setItem('qqb-chat-phrases', JSON.stringify(phrases.value))
  } catch {
    // ignore
  }
}

async function onHeaderCommand(cmd: string) {
  const c = active.value
  if (!c) return
  if (cmd === 'copy_id') await copy(String(c.id))
  else if (cmd === 'copy_openid') {
    const oid = c.type === 'group' ? c.group_openid : (c.openids?.[0]?.openid || '')
    if (oid) await copy(oid)
    else ElMessage.warning('没有可复制的 openid')
  } else if (cmd === 'mapping') router.push('/mappings')
  else if (cmd === 'reload') loadHistory(true)
}

async function copy(text: string) {
  const ok = await copyText(text)
  ok ? ElMessage.success('已复制') : ElMessage.warning('复制失败')
}

// ---------------- 展示辅助 ----------------
const PALETTE = ['linear-gradient(135deg,#3b82f6,#6366f1)', 'linear-gradient(135deg,#10b981,#059669)', 'linear-gradient(135deg,#f59e0b,#d97706)', 'linear-gradient(135deg,#ef4444,#dc2626)', 'linear-gradient(135deg,#8b5cf6,#7c3aed)', 'linear-gradient(135deg,#06b6d4,#0891b2)', 'linear-gradient(135deg,#ec4899,#db2777)']

function avatarColor(c: any) {
  const s = String(c?.id ?? c?.title ?? '0')
  let h = 0
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0
  return PALETTE[h % PALETTE.length]
}

function avatarText(c: any) {
  const t = String(c?.title || '').trim()
  return t ? t.slice(0, 1) : (c?.type === 'group' ? '群' : 'Q')
}

function senderInitial(m: any) {
  const t = String(m.sender?.card || m.sender?.nickname || '?')
  return t.slice(0, 1)
}

function segsOf(m: any): any[] {
  const segs = Array.isArray(m.segments) ? m.segments : null
  if (segs && segs.length) {
    return segs.map((s: any) => ({ type: s?.type || 'text', data: s?.data || {} }))
  }
  return [{ type: 'text', data: { text: m.text || '[非文本消息]' } }]
}

function imgSrc(seg: any): string {
  const d = seg?.data || {}
  const u = String(d.url || '')
  if (u.startsWith('http://') || u.startsWith('https://')) return u
  const f = String(d.file || '')
  if (f.startsWith('http://') || f.startsWith('https://')) return f
  return ''
}

function segLabel(t: string) {
  return ({ image: '图片', face: '表情', record: '语音', video: '视频', file: '文件', reply: '回复', json: '卡片', xml: '卡片', forward: '合并转发', poke: '戳一戳' } as Record<string, string>)[t] || t
}

function atName(qq: any) {
  const q = String(qq ?? '')
  if (q.toLowerCase() === 'all') return '全体成员'
  const m = (detail.value?.members || []).find((x: any) => String(x.user_id) === q)
  if (m) return m.card || m.nickname || q
  return q
}

function showDateDivider(idx: number) {
  if (idx === 0) return true
  const cur = new Date((messages.value[idx].ts || 0) * 1000)
  const prev = new Date((messages.value[idx - 1].ts || 0) * 1000)
  return cur.getFullYear() !== prev.getFullYear() || cur.getMonth() !== prev.getMonth() || cur.getDate() !== prev.getDate()
}

function dateLabel(ts: number) {
  const d = new Date((ts || 0) * 1000)
  const now = new Date()
  const sameDay = (a: Date, b: Date) => a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate()
  if (sameDay(d, now)) return '今天'
  const y = new Date(now.getTime() - 86400000)
  if (sameDay(d, y)) return '昨天'
  const pad = (n: number) => (n < 10 ? '0' + n : '' + n)
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

function shortTime(ts: number) {
  if (!ts) return ''
  const d = new Date(ts * 1000)
  const now = new Date()
  const pad = (n: number) => (n < 10 ? '0' + n : '' + n)
  if (d.toDateString() === now.toDateString()) return `${pad(d.getHours())}:${pad(d.getMinutes())}`
  if (d.getFullYear() === now.getFullYear()) return `${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

function modeLabel(m: any) {
  const mode = m.mode || (m.status === 'failed' ? 'none' : '')
  if (m.direction === 'inbound') return m.source === 'official' ? '官方入站' : '野机入站'
  const map: Record<string, string> = { passive: '被动回复', proactive: '主动消息', fallback: '回退野机', mixed: '被动+主动', manual_onebot: '经野机', none: '未发送' }
  return map[mode] || mode || '已发送'
}

function modeLabelText(mode: string) {
  const map: Record<string, string> = { passive: '被动回复', proactive: '主动消息', fallback: '回退野机', mixed: '被动+主动', manual_onebot: '经野机', none: '未发送' }
  return map[mode] || mode || '已发送'
}

function modeTagType(m: any): 'success' | 'warning' | 'info' | 'danger' | 'primary' {
  if (m.direction === 'inbound') return m.source === 'official' ? 'primary' : 'success'
  const mode = m.mode || ''
  if (m.status === 'failed') return 'danger'
  if (mode === 'passive' || mode === 'mixed') return 'success'
  if (mode === 'proactive') return 'warning'
  return 'info'
}

// ---------------- 实时消息（WebSocket） ----------------
function convKeyOfRecord(d: any): string | null {
  if (d.group_id) return `g:${d.group_id}`
  if (d.user_id) return `p:${d.user_id}`
  return null
}

function handleChatEvent(d: any) {
  if (!d) return
  const key = convKeyOfRecord(d)
  if (!key) return
  const item = recordToItem(d)
  const conv = convs.value.find((c) => c.key === key)
  if (conv) {
    conv.last_text = d.text_summary || d.text || ''
    conv.last_ts = d.created_at || d.ts || 0
    conv.last_direction = d.direction
    conv.last_status = d.status
  }
  if (active.value && active.value.key === key) {
    if (!messages.value.some((m) => m.id === item.id)) {
      messages.value.push(item)
      messages.value.sort((a, b) => a.id - b.id)
      if (nearBottom.value || item.direction === 'outbound' || item.direction === 'notice') scrollToBottom(true)
    }
  } else {
    unread[key] = (unread[key] || 0) + 1
  }
}

watch(
  () => statusStore.chatTick,
  () => {
    const evt = statusStore.chatEvents[0]
    handleChatEvent(evt)
  },
)

const refreshOnMapping = debounce(() => {
  loadConversations()
}, 400)
watch(() => statusStore.mappingsTick, refreshOnMapping)

// ---------------- 生命周期 ----------------
onMounted(async () => {
  try {
    const saved = localStorage.getItem('qqb-chat-phrases')
    if (saved) phrases.value = JSON.parse(saved)
  } catch {
    phrases.value = []
  }
  await configStore.ensure().catch(() => {})
  await loadConversations()
  // 支持 /chat?key=g:123 或 ?type=group&id=123 直接打开会话
  const params = new URLSearchParams(location.search)
  const key = params.get('key')
  const type = params.get('type')
  const id = params.get('id')
  const target = key ? convs.value.find((c) => c.key === key) : (type && id ? convs.value.find((c) => c.key === `${type === 'group' ? 'g' : 'p'}:${id}`) : null)
  if (target) selectConv(target)
})

onUnmounted(() => {
  drawer.visible = false
})
</script>

<style scoped>
.chat-page {
  display: flex;
  gap: 12px;
  height: calc(100vh - var(--header-h) - 46px);
  min-height: 520px;
  min-width: 0;
}

/* ---------- 会话列表 ---------- */
.conv-panel {
  width: 286px;
  flex: none;
  display: flex;
  flex-direction: column;
  padding: 0;
  overflow: hidden;
}
.conv-head {
  padding: 12px 12px 8px;
  border-bottom: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.type-filter {
  display: flex;
  width: 100%;
}
.type-filter :deep(.el-radio-button) {
  flex: 1;
}
.type-filter :deep(.el-radio-button__inner) {
  width: 100%;
  padding-left: 4px;
  padding-right: 4px;
}
.conv-list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 6px;
}
.conv-item {
  position: relative;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 8px;
  border-radius: 10px;
  cursor: pointer;
  transition: background 0.12s ease;
}
.conv-item:hover {
  background: var(--panel-2);
}
.conv-item.active {
  background: var(--accent-soft);
}
.conv-avatar {
  width: 38px;
  height: 38px;
  flex: none;
  border-radius: 10px;
  color: #fff;
  font-weight: 700;
  font-size: 16px;
  display: flex;
  align-items: center;
  justify-content: center;
}
.conv-main {
  flex: 1;
  min-width: 0;
}
.conv-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}
.conv-title {
  font-size: 13.5px;
  font-weight: 600;
}
.conv-time {
  font-size: 11px;
  color: var(--muted);
  white-space: nowrap;
  flex: none;
}
.conv-sub {
  display: flex;
  align-items: center;
  gap: 5px;
  margin-top: 3px;
  min-width: 0;
}
.conv-tag {
  flex: none;
  height: 18px;
  padding: 0 4px;
  font-size: 10px;
}
.conv-last {
  font-size: 12px;
  color: var(--muted);
  min-width: 0;
}
.conv-last.failed {
  color: var(--bad);
}
.unread-badge {
  position: absolute;
  right: 6px;
  bottom: 6px;
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  border-radius: 9px;
  background: var(--bad);
  color: #fff;
  font-size: 11px;
  line-height: 18px;
  text-align: center;
  font-weight: 600;
}
.conv-foot {
  flex: none;
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 6px 8px;
  border-top: 1px solid var(--border);
  justify-content: space-between;
}

/* ---------- 对话窗口 ---------- */
.chat-panel {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  padding: 0;
  overflow: hidden;
}
.chat-header {
  flex: none;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 14px;
  border-bottom: 1px solid var(--border);
  min-width: 0;
}
.chat-avatar {
  width: 38px;
  height: 38px;
  flex: none;
  border-radius: 10px;
  color: #fff;
  font-weight: 700;
  font-size: 16px;
  display: flex;
  align-items: center;
  justify-content: center;
}
.chat-title-wrap {
  flex: 1;
  min-width: 0;
}
.chat-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
  font-size: 15px;
  min-width: 0;
  flex-wrap: wrap;
}
.chat-sub {
  margin-top: 2px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.chat-header-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex: none;
}
.warn-text {
  color: var(--warn);
}

.msg-list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 12px 16px 8px;
  background:
    radial-gradient(600px 300px at 100% 0%, rgba(59, 130, 246, 0.04), transparent 60%),
    var(--panel-2);
}
.load-more {
  text-align: center;
  padding: 2px 0 6px;
}
.date-divider {
  text-align: center;
  margin: 10px 0 6px;
}
.date-divider span {
  display: inline-block;
  padding: 2px 10px;
  border-radius: 999px;
  background: var(--panel);
  border: 1px solid var(--border);
  font-size: 11px;
  color: var(--muted);
}
.msg-row {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
  align-items: flex-start;
}
.notice-row {
  text-align: center;
  margin: 6px 0 10px;
}
.notice-text {
  display: inline-block;
  max-width: 92%;
  padding: 3px 10px;
  border-radius: 999px;
  background: var(--panel);
  border: 1px dashed var(--border);
  font-size: 12px;
  color: var(--muted);
  line-height: 1.6;
  word-break: break-word;
}
.msg-row.out {
  justify-content: flex-end;
}
.msg-avatar {
  width: 34px;
  height: 34px;
  flex: none;
  border-radius: 10px;
  color: #fff;
  font-weight: 700;
  font-size: 14px;
  display: flex;
  align-items: center;
  justify-content: center;
}
.msg-avatar.bot {
  border-radius: 50%;
}
.msg-bubble-wrap {
  max-width: min(76%, 680px);
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.msg-row.out .msg-bubble-wrap {
  align-items: flex-end;
}
.msg-meta {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  font-size: 12px;
  color: var(--muted);
}
.msg-sender {
  font-weight: 600;
  color: var(--text);
  font-size: 12.5px;
}
.msg-bubble {
  padding: 8px 12px;
  border-radius: 12px;
  font-size: 14px;
  line-height: 1.6;
  word-break: break-word;
  white-space: pre-wrap;
  min-width: 0;
  max-width: 100%;
  border: 1px solid var(--border);
}
.msg-bubble.in {
  background: var(--panel);
  border-top-left-radius: 4px;
}
.msg-bubble.out {
  background: linear-gradient(135deg, rgba(59, 130, 246, 0.16), rgba(99, 102, 241, 0.12));
  border-color: rgba(59, 130, 246, 0.28);
  border-top-right-radius: 4px;
}
.msg-bubble.out.failed {
  background: rgba(220, 38, 38, 0.08);
  border-color: rgba(220, 38, 38, 0.35);
}
.msg-bubble .seg-text {
  white-space: pre-wrap;
}
.seg-at {
  color: var(--el-color-primary);
  font-weight: 500;
}
.seg-image {
  display: inline-block;
  vertical-align: middle;
}
.bubble-img {
  max-width: 220px;
  max-height: 220px;
  border-radius: 8px;
  display: block;
  cursor: zoom-in;
}
.seg-other {
  color: var(--muted);
}
.seg-link {
  color: var(--el-color-primary);
  text-decoration: underline;
  font-size: 12px;
  word-break: break-all;
}
.msg-time {
  line-height: 1.4;
}
.err-text {
  color: var(--bad);
}
.msg-time .el-button {
  height: 16px;
  padding: 0 4px;
  font-size: 11px;
}

/* ---------- 输入区 ---------- */
.composer {
  flex: none;
  border-top: 1px solid var(--border);
  padding: 8px 12px 10px;
  display: flex;
  flex-direction: column;
  gap: 6px;
  background: var(--panel);
}
.chip-row {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.img-chip {
  position: relative;
  width: 46px;
  height: 46px;
  border-radius: 8px;
  overflow: hidden;
  border: 1px solid var(--border);
  background: var(--panel-2);
}
.img-chip img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.img-remove {
  position: absolute;
  right: 0;
  top: 0;
  width: 16px;
  height: 16px;
  border-bottom-left-radius: 6px;
  background: rgba(0, 0, 0, 0.6);
  color: #fff;
  font-size: 11px;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}
.composer-tools {
  display: flex;
  align-items: center;
  gap: 2px;
  flex-wrap: wrap;
  min-width: 0;
}
.composer-tools .el-button {
  padding: 4px 6px;
  height: 26px;
  color: var(--muted);
}
.composer-tools .el-button:hover {
  color: var(--el-color-primary);
}
.at-btn {
  font-size: 16px;
  font-weight: 700;
  line-height: 1;
}
.composer-main {
  display: flex;
  gap: 8px;
  align-items: flex-end;
}
.composer-main .el-textarea {
  flex: 1;
  min-width: 0;
}
.composer-main :deep(.el-textarea__inner) {
  border-radius: 10px;
  padding: 8px 12px;
  font-size: 14px;
  line-height: 1.55;
  background: var(--panel-2);
}
.send-col {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
  flex: none;
}
.send-col .el-button {
  height: 36px;
}

/* ---------- 空状态 ---------- */
.chat-empty {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  color: var(--muted);
  padding: 24px;
  text-align: center;
}
.chat-empty .empty-title {
  font-size: 16px;
  font-weight: 600;
  color: var(--text);
}

/* ---------- 弹出层 ---------- */
.emoji-grid {
  display: grid;
  grid-template-columns: repeat(7, 1fr);
  gap: 2px;
}
.emoji-item {
  font-size: 20px;
  text-align: center;
  cursor: pointer;
  border-radius: 6px;
  padding: 3px 0;
  line-height: 1.3;
}
.emoji-item:hover {
  background: var(--accent-soft);
}
.pop-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 13px;
  font-weight: 600;
  margin-bottom: 6px;
}
.member-pick-list {
  max-height: 240px;
  overflow-y: auto;
}
.member-pick {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 8px;
  border-radius: 8px;
  cursor: pointer;
  font-size: 13px;
}
.member-pick:hover {
  background: var(--accent-soft);
}
.pick-name {
  flex: 1;
  min-width: 0;
}
.phrase-list {
  max-height: 200px;
  overflow-y: auto;
}
.phrase-item {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 2px 0;
  font-size: 13px;
}
.phrase-text {
  flex: 1;
  cursor: pointer;
  padding: 4px 6px;
  border-radius: 6px;
}
.phrase-text:hover {
  background: var(--accent-soft);
}
.adv-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  font-size: 12.5px;
  margin-bottom: 6px;
  flex-wrap: wrap;
}
.mono-input :deep(textarea) {
  font-family: 'Cascadia Code', Consolas, 'SF Mono', Menlo, monospace;
  font-size: 12px;
}

/* ---------- 抽屉内容 ---------- */
.info-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 16px;
}
.info-item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 8px 10px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--panel-2);
  min-width: 0;
  font-size: 13px;
}
.info-item span {
  font-size: 11.5px;
  color: var(--muted);
}
.info-item b {
  font-weight: 500;
  word-break: break-word;
}
.break {
  word-break: break-all;
}
.sub-title {
  font-weight: 600;
  font-size: 13.5px;
  margin: 14px 0 8px;
  display: flex;
  align-items: center;
  gap: 6px;
}
.sub-title::before {
  content: '';
  width: 3px;
  height: 13px;
  border-radius: 2px;
  background: var(--el-color-primary);
}
.drawer-actions {
  display: flex;
  gap: 8px;
  margin-top: 16px;
  flex-wrap: wrap;
}
.member-cell {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.mini-avatar {
  width: 28px;
  height: 28px;
  flex: none;
  border-radius: 8px;
  color: #fff;
  font-weight: 700;
  font-size: 12px;
  display: flex;
  align-items: center;
  justify-content: center;
}
.member-names {
  min-width: 0;
  line-height: 1.3;
}
.ann-card {
  margin-bottom: 8px;
}
.map-card {
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--panel-2);
  padding: 9px 12px;
  margin-bottom: 8px;
  line-height: 1.65;
  min-width: 0;
}
.map-card.clickable {
  cursor: pointer;
}
.map-card.clickable:hover {
  border-color: var(--el-color-primary);
}
.map-head {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 4px;
  min-width: 0;
}
.map-head .mono {
  flex: 1;
  min-width: 0;
}

@media (max-width: 1280px) {
  .conv-panel {
    width: 232px;
  }
  .msg-bubble-wrap {
    max-width: 84%;
  }
  .chat-header-actions .hide-sm {
    display: none;
  }
}
</style>
