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
          :class="{ active: active && active.key === c.key, pinned: c.pinned }"
          @click="selectConv(c)"
        >
          <UserAvatar :src="c.avatar_url" :text="c.title" :size="38" />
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
          <el-tooltip :content="c.pinned ? '取消置顶' : '置顶'" placement="right">
            <el-button class="pin-btn" :class="{ on: c.pinned }" text size="small" @click.stop="togglePin(c)">
              <el-icon :size="14"><StarFilled v-if="c.pinned" /><Star v-else /></el-icon>
            </el-button>
          </el-tooltip>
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
          <UserAvatar :src="active.avatar_url" :text="active.title" :size="38" />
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
            <el-tooltip content="搜索聊天记录">
              <el-button size="small" :type="searchOpen ? 'primary' : ''" :plain="searchOpen" @click="toggleSearch"><el-icon><Search /></el-icon></el-button>
            </el-tooltip>
            <el-button size="small" :type="sideOpen ? 'primary' : ''" :plain="sideOpen" @click="sideOpen = !sideOpen">
              <el-icon><component :is="sideOpen ? 'DArrowRight' : 'DArrowLeft'" /></el-icon>&nbsp;{{ active.type === 'group' ? '群信息' : '联系人' }}
            </el-button>
            <el-tooltip content="刷新群资料 / 野机成员 / 公告">
              <el-button size="small" :loading="refreshing" @click="refreshConv"><el-icon><Refresh /></el-icon></el-button>
            </el-tooltip>
            <el-dropdown trigger="click" @command="onHeaderCommand">
              <el-button size="small"><el-icon><MoreFilled /></el-icon></el-button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item command="copy_id"><el-icon><CopyDocument /></el-icon>复制{{ active.type === 'group' ? '群号' : 'QQ 号' }}</el-dropdown-item>
                  <el-dropdown-item command="copy_openid"><el-icon><CopyDocument /></el-icon>复制 openid</el-dropdown-item>
                  <el-dropdown-item command="export"><el-icon><Download /></el-icon>导出聊天记录（txt）</el-dropdown-item>
                  <el-dropdown-item command="reload"><el-icon><Refresh /></el-icon>重新加载历史消息</el-dropdown-item>
                  <el-dropdown-item command="mapping" divided><el-icon><Collection /></el-icon>去映射管理</el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
          </div>
        </div>

        <div v-if="searchOpen" class="chat-search-bar">
          <el-input v-model="searchQ" size="small" clearable placeholder="搜索本会话的聊天记录（关键字，防抖自动搜索）" :prefix-icon="Search" />
          <span v-if="searchQ" class="small muted">找到 {{ messages.length }} 条{{ hasMore ? '（还有更早的，可继续加载）' : '' }}</span>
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
                  <el-tag v-if="m.recalled" size="small" type="info" effect="plain">已撤回</el-tag>
                  <span class="small muted">{{ m.source === 'onebot' ? '经野机' : '官方机器人' }}</span>
                </div>
                <div class="msg-bubble out" :class="{ failed: m.status === 'failed', recalled: m.recalled }">
                  <div v-if="m.reply_to && (m.reply_to.label || m.reply_to.msg_id)" class="reply-line">
                    <el-icon><ChatLineSquare /></el-icon><span class="ellipsis">回复 {{ m.reply_to.label || ('消息 ' + shortText(m.reply_to.msg_id, 14)) }}</span>
                  </div>
                  <template v-if="!m.recalled">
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
                  </template>
                  <span v-else class="recalled-text">该消息已撤回</span>
                </div>
                <div class="msg-time small muted">
                  {{ fmtClock(m.ts) }} · <span class="mono">#{{ m.id }}</span>
                  <span v-if="m.error" class="err-text" :title="m.error"> · {{ shortText(m.error, 70) }}</span>
                  <el-button v-if="canRecall(m)" text size="small" class="danger-link" @click="recallMsg(m)">撤回</el-button>
                </div>
              </div>
              <UserAvatar :src="botAvatar" :text="'机'" :size="34" round />
            </div>

            <!-- 入站（群成员 / 好友） -->
            <div v-else class="msg-row in">
              <UserAvatar :src="userAvatar(m.sender?.user_id || m.user_id)" :text="senderInitial(m)" :size="34" round />
              <div class="msg-bubble-wrap">
                <div class="msg-meta">
                  <span class="msg-sender">{{ m.sender?.card || m.sender?.nickname || ('用户 ' + (m.sender?.user_id || m.user_id || '?')) }}</span>
                  <span v-if="m.sender?.user_id" class="small muted mono">{{ m.sender.user_id }}</span>
                  <el-tag v-if="m.sender?.role === 'owner'" size="small" type="danger" effect="light">群主</el-tag>
                  <el-tag v-else-if="m.sender?.role === 'admin'" size="small" type="warning" effect="light">管理员</el-tag>
                  <el-tag size="small" effect="plain" type="info">{{ m.source === 'official' ? '官方' : '野机' }}</el-tag>
                  <el-tag v-if="m.recalled" size="small" type="info" effect="plain">已撤回</el-tag>
                </div>
                <div class="msg-bubble in" :class="{ recalled: m.recalled }">
                  <template v-if="!m.recalled">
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
                  </template>
                  <span v-else class="recalled-text">该消息已撤回</span>
                </div>
                <div class="msg-time small muted">
                  {{ fmtClock(m.ts) }}
                  <el-button v-if="m.official_msg_id" text size="small" @click="setReply(m)">回复</el-button>
                  <el-button text size="small" @click="quoteText(m)">引用</el-button>
                  <el-button v-if="canRecall(m)" text size="small" class="danger-link" @click="recallMsg(m)">撤回</el-button>
                  <el-button text size="small" v-if="m.sender?.user_id" @click="copy(String(m.sender.user_id))">复制 QQ</el-button>
                </div>
              </div>
            </div>
          </template>
          <div ref="bottomAnchor"></div>
        </div>

        <!-- ======================= 输入区 ======================= -->
        <div class="composer">
          <div v-if="atList.length || pendingImages.length || quoted || replyTarget" class="chip-row">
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
                  <div v-if="!filteredMembers.length" class="empty-tip small" style="padding: 12px">暂无成员数据。先点右侧「群信息 → 成员 → 刷新」，或等野机目录拉取完成。</div>
                  <div v-for="m in filteredMembers" :key="m.user_id" class="member-pick" @click="addMention(String(m.user_id))">
                    <UserAvatar :src="m.avatar_url" :text="m.card || m.nickname || '?'" :size="22" round />
                    <span class="pick-name ellipsis">{{ m.card || m.nickname || m.user_id }}</span>
                    <span class="small muted mono">{{ m.user_id }}</span>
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
            <span class="small muted hide-sm">Enter 发送 · Shift+Enter 换行 · 支持粘贴图片</span>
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
        <div class="small muted" style="max-width: 480px; line-height: 1.8">
          消息会实时接收并展示（官方 + 野机去重后的群消息与私聊）。发送默认由官方机器人代发：被动回复优先 → 主动消息 → 按配置回退野机；管理员在面板发消息不受「只读模式」限制。
          支持文本、@成员、图片（上传 / 粘贴 / 链接）、Markdown 与按钮 keyboard、引用与回复、撤回、常用语；右侧常驻群信息 / 成员管理 / 群公告 / 入群申请面板（可收起）。
        </div>
      </div>
    </section>

    <!-- ======================= 右：群信息 / 成员 / 公告 / 申请 面板（可收起） ======================= -->
    <aside v-if="sideOpen && active" class="side-panel card">
      <div class="side-head">
        <span class="side-title">{{ active.type === 'group' ? '群信息' : '联系人' }}</span>
        <el-tooltip content="收起右侧面板" placement="bottom">
          <el-button size="small" text @click="sideOpen = false"><el-icon><DArrowRight /></el-icon></el-button>
        </el-tooltip>
      </div>

      <!-- 群聊 -->
      <template v-if="active.type === 'group'">
        <el-tabs v-model="sideTab" class="side-tabs" @tab-change="onSideTabChange">
          <el-tab-pane label="成员" name="members">
            <div class="side-toolbar">
              <el-input v-model="memberSearch" size="small" placeholder="搜索成员" clearable style="flex: 1" :prefix-icon="Search" />
              <el-button size="small" :loading="refreshing" title="从野机刷新成员" @click="refreshConv"><el-icon><Refresh /></el-icon></el-button>
              <el-button size="small" :loading="muteLoading" title="查询禁言状态" @click="loadMuteState"><el-icon><Lock /></el-icon></el-button>
            </div>
            <el-alert v-if="!onebotOnline && !officialOnline" type="warning" :closable="false" show-icon style="margin-bottom: 8px"
              title="官方机器人与野机都不在线：禁言 / 踢人 / 改名片暂不可用，仍可查看成员列表。" />
            <div v-else-if="!onebotOnline" class="small muted" style="margin-bottom: 6px">野机不在线：禁言 / 踢人会优先走官方接口（需机器人是管理员且成员有 member_openid 映射）；改名片需要野机在线。</div>
            <div v-if="muteState && muteState.ok" class="mute-banner">
              <el-icon><Lock /></el-icon>
              当前禁言中 {{ mutedMembers.length }} 人
              <el-tag v-if="muteState.global_rule?.mode && muteState.global_rule.mode !== 'none'" size="small" type="danger" effect="light" style="margin-left: 4px">全员禁言：{{ muteState.global_rule.mode }}</el-tag>
              <el-tag size="small" effect="plain" style="margin-left: 4px">{{ muteState.source === 'official' ? '官方接口' : '野机 get_group_shut_list' }}</el-tag>
            </div>
            <div v-else-if="muteState && !muteState.ok" class="small muted" style="margin-bottom: 6px">禁言状态查询失败：{{ muteState.error }}</div>
            <div class="member-list" v-loading="detailLoading">
              <div v-if="!filteredMembers.length" class="empty-tip">暂无成员数据。点击刷新从野机 get_group_member_list 拉取。</div>
              <div v-for="m in filteredMembers" :key="m.user_id" class="member-row" :class="{ muted: isMuted(m) }">
                <UserAvatar :src="m.avatar_url" :text="m.card || m.nickname || '?'" :size="32" round />
                <div class="member-names">
                  <div class="member-line">
                    <span class="ellipsis m-name" :title="m.card || m.nickname">{{ m.card || m.nickname || '（无昵称）' }}</span>
                    <el-tag v-if="m.role === 'owner'" size="small" type="danger" effect="light" class="mini-tag">群主</el-tag>
                    <el-tag v-else-if="m.role === 'admin'" size="small" type="warning" effect="light" class="mini-tag">管理</el-tag>
                    <el-tag v-if="isMuted(m)" size="small" type="info" effect="dark" class="mini-tag">禁言中</el-tag>
                    <el-tag v-if="m.bound" size="small" type="success" effect="plain" class="mini-tag">已绑定</el-tag>
                  </div>
                  <div class="small muted ellipsis">{{ m.nickname && m.card && m.card !== m.nickname ? m.nickname + ' · ' : '' }}<span class="mono">{{ m.user_id }}</span></div>
                </div>
                <el-dropdown trigger="click" @command="(cmd: string) => onMemberCommand(m, cmd)" :disabled="!onebotOnline && !officialOnline">
                  <el-button size="small" text><el-icon><MoreFilled /></el-icon></el-button>
                  <template #dropdown>
                    <el-dropdown-menu>
                      <el-dropdown-item command="ban:600">禁言 10 分钟</el-dropdown-item>
                      <el-dropdown-item command="ban:3600">禁言 1 小时</el-dropdown-item>
                      <el-dropdown-item command="ban:86400">禁言 1 天</el-dropdown-item>
                      <el-dropdown-item command="ban:0">解除禁言</el-dropdown-item>
                      <el-dropdown-item command="set_card" divided :disabled="!onebotOnline">设置群名片…</el-dropdown-item>
                      <el-dropdown-item command="copy_qq">复制 QQ 号</el-dropdown-item>
                      <el-dropdown-item command="openid" :disabled="!m.openid">复制 openid</el-dropdown-item>
                      <el-dropdown-item command="kick" divided><span style="color: var(--bad)">移出本群…</span></el-dropdown-item>
                    </el-dropdown-menu>
                  </template>
                </el-dropdown>
              </div>
            </div>
          </el-tab-pane>

          <el-tab-pane label="资料" name="info">
            <div v-loading="detailLoading" class="side-scroll">
              <template v-if="detail && detail.group">
                <div class="info-grid">
                  <div class="info-item"><span>真实群号</span><b class="mono">{{ detail.group.group_id }}</b></div>
                  <div class="info-item"><span>映射状态</span><b><el-tag size="small" :type="detail.group.status === 'confirmed' ? 'success' : 'info'" effect="light">{{ detail.group.status }}</el-tag></b></div>
                  <div class="info-item wide"><span>官方群 openid</span><b class="mono small break">{{ detail.group.group_openid }}</b></div>
                  <div class="info-item"><span>虚拟 ID（别名）</span><b class="mono">{{ detail.group.virtual_id }}</b></div>
                  <div class="info-item"><span>来源 / 置信度</span><b>{{ detail.group.source }} / {{ Math.round((detail.group.confidence || 0) * 100) }}%</b></div>
                </div>
                <div class="sub-title">官方资料（/info + /bot_state）</div>
                <div class="info-grid">
                  <div class="info-item"><span>官方群名</span><b>{{ detail.official?.group_name || detail.group.group_name || '—' }}</b></div>
                  <div class="info-item"><span>官方成员数</span><b>{{ detail.official?.member_count ?? '—' }}</b></div>
                  <div class="info-item"><span>入群时间</span><b>{{ fmtJoined(detail.official?.joined_at) }}</b></div>
                  <div class="info-item"><span>机器人是否管理员</span><b>{{ detail.official?.bot_is_admin === true ? '是' : detail.official?.bot_is_admin === false ? '否' : '未知' }}</b></div>
                  <div class="info-item wide" v-if="detail.official?.admin_permissions"><span>管理员权限</span><b class="small break">{{ prettyJson(detail.official.admin_permissions) }}</b></div>
                </div>
                <div class="sub-title">野机资料（OneBot）</div>
                <div class="info-grid">
                  <div class="info-item"><span>野机群名</span><b>{{ detail.wild?.group_name || '—' }}</b></div>
                  <div class="info-item"><span>野机成员数</span><b>{{ detail.wild?.member_count || '—' }}</b></div>
                  <div class="info-item"><span>群主 QQ</span><b class="mono">{{ detail.wild?.owner_id || '—' }}</b></div>
                  <div class="info-item"><span>目录更新时间</span><b>{{ detail.wild?.updated_at ? fmtTime(detail.wild.updated_at, false) : '—' }}</b></div>
                </div>
                <div class="side-actions">
                  <el-button size="small" type="primary" :loading="refreshing" @click="refreshConv"><el-icon><Refresh /></el-icon>&nbsp;刷新官方资料 + 野机成员</el-button>
                </div>
              </template>
              <div v-else class="empty-tip">暂无群资料</div>
            </div>
          </el-tab-pane>

          <el-tab-pane label="公告" name="announces">
            <div class="side-toolbar">
              <el-button size="small" type="primary" :loading="annLoading" @click="loadAnnounces(true)"><el-icon><Refresh /></el-icon>&nbsp;{{ annLoaded ? '刷新群公告' : '获取群公告' }}</el-button>
              <span class="small muted">官方 /announces</span>
            </div>
            <el-alert v-if="annError" type="warning" :closable="false" show-icon :title="annError" style="margin-bottom: 8px" />
            <div class="side-scroll">
              <div v-if="annLoaded && !annError && !annItems.length" class="empty-tip">该群暂无公告 / 入群须知（或机器人无权限读取）</div>
              <div v-if="!annLoaded && !annLoading" class="empty-tip">点击「获取群公告」从官方接口拉取</div>
              <div v-for="(a, i) in annItems" :key="i" class="ann-card">
                <div class="ann-head">
                  <el-tag size="small" :type="a.type === 'instruction' ? 'warning' : 'primary'" effect="light">{{ a.type === 'instruction' ? '入群须知' : '群公告' }}</el-tag>
                  <el-tag v-if="a.pinned" size="small" type="danger" effect="plain">置顶</el-tag>
                  <span class="small muted">{{ annTime(a.publish_time) }}</span>
                  <span class="spacer"></span>
                  <span class="small muted" v-if="a.read_count"><el-icon><View /></el-icon> {{ a.read_count }}</span>
                </div>
                <div class="ann-content">{{ a.content }}</div>
                <div v-if="a.images && a.images.length" class="ann-images">
                  <el-image v-for="(img, k) in a.images" :key="k" :src="img" :preview-src-list="a.images" :initial-index="k" fit="cover" class="ann-img" preview-teleported />
                </div>
                <div class="ann-foot small muted" v-if="a.publisher_name || a.publisher_openid">发布人：{{ a.publisher_name || a.publisher_openid }}</div>
              </div>
              <div v-if="annNextCursor" style="text-align: center; margin-top: 8px">
                <el-button size="small" :loading="annLoading" @click="loadAnnounces(false)">加载更多公告</el-button>
              </div>
            </div>
          </el-tab-pane>

          <el-tab-pane label="入群申请" name="requests">
            <div class="side-toolbar">
              <el-button size="small" type="primary" :loading="joinLoading" @click="loadJoinRequests(true)"><el-icon><Refresh /></el-icon>&nbsp;刷新申请列表</el-button>
              <span class="small muted">官方 /join_request_list</span>
            </div>
            <el-alert v-if="joinError" type="warning" :closable="false" show-icon :title="joinError" style="margin-bottom: 8px" />
            <div class="side-scroll">
              <div v-if="joinLoaded && !joinError && !joinReqs.length" class="empty-tip">当前没有待处理的入群申请</div>
              <div v-if="!joinLoaded && !joinLoading" class="empty-tip">点击「刷新申请列表」拉取入群申请</div>
              <div v-for="(j, i) in joinReqs" :key="j.join_request_id || i" class="join-card">
                <UserAvatar :src="avatarForOpenid(j.member_openid)" :text="j.username || j.nickname || '?'" :size="34" round />
                <div class="join-main">
                  <div class="join-name">{{ j.username || j.nickname || j.nickname_openid || '申请人' }} <span class="small muted mono">{{ j.member_openid }}</span></div>
                  <div class="small muted">申请 ID：<span class="mono">{{ j.join_request_id || '—' }}</span></div>
                  <div v-if="j.risk_tips || j.comment || j.verify_content" class="small warn-text">验证信息：{{ j.risk_tips || j.comment || j.verify_content }}</div>
                </div>
                <div class="join-actions" v-if="j.member_openid">
                  <el-button size="small" type="success" plain :loading="joinActing === j.member_openid" @click="actJoin(j, 'approve')">通过</el-button>
                  <el-button size="small" type="danger" plain :loading="joinActing === j.member_openid" @click="actJoin(j, 'decline')">拒绝</el-button>
                </div>
              </div>
              <div v-if="joinNextCursor" style="text-align: center; margin-top: 8px">
                <el-button size="small" :loading="joinLoading" @click="loadJoinRequests(false)">加载更多申请</el-button>
              </div>
            </div>
          </el-tab-pane>
        </el-tabs>
      </template>

      <!-- 私聊联系人 -->
      <template v-else>
        <div class="side-scroll" v-loading="detailLoading">
          <template v-if="pdetail">
            <div class="contact-head">
              <UserAvatar :src="pdetail.avatar_url" :text="pdetail.qq_id" :size="48" round />
              <div>
                <div class="contact-name">{{ pdetail.qq_id }}</div>
                <div class="small muted">{{ pdetail.friend ? (pdetail.friend.remark ? '好友（备注：' + pdetail.friend.remark + '）' : '好友') : '未在野机好友列表中' }}</div>
              </div>
            </div>
            <div class="info-grid">
              <div class="info-item"><span>user_openid 映射</span><b>{{ pdetail.has_user_openid ? '有（官方单聊可用）' : '无（官方单聊可能失败）' }}</b></div>
              <div class="info-item"><span>好友</span><b>{{ pdetail.friend ? '是' : '否' }}</b></div>
              <div class="info-item"><span>官方主动消息</span><b>{{ officialUserAvailable ? (pdetail.official_user.allow_proactive_msg === true ? '允许' : pdetail.official_user.allow_proactive_msg === false ? '已关闭' : '未知') : '未查询' }}</b></div>
            </div>
            <div class="side-actions">
              <el-button size="small" type="primary" :loading="officialUserLoading" @click="loadOfficialUserInfo"><el-icon><User /></el-icon>&nbsp;拉取官方用户信息</el-button>
            </div>
            <div v-if="officialUserAvailable" class="official-user-box">
              <UserAvatar v-if="pdetail.official_user.avatar" :src="pdetail.official_user.avatar" :text="pdetail.official_user.username" :size="36" round />
              <div>
                <div>{{ pdetail.official_user.username || '（无昵称）' }}</div>
                <div class="small muted mono ellipsis" :title="pdetail.official_user.union_openid">union_openid: {{ pdetail.official_user.union_openid || '—' }}</div>
              </div>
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
                来源：{{ u.source }} · 置信度 {{ Math.round((u.confidence || 0) * 100) }}% · 最近活跃：{{ u.last_seen_at ? fmtTime(u.last_seen_at, false) : '—' }}
              </div>
            </div>
            <div class="sub-title">出现过的群（{{ pdetail.groups.length }}）</div>
            <div v-if="!pdetail.groups.length" class="empty-tip">—</div>
            <div v-for="g in pdetail.groups" :key="g.group_openid || g.group_id" class="map-card" :class="{ clickable: g.bound }" @click="g.bound && switchToGroup(g)">
              <div class="map-head">
                <b class="ellipsis">{{ g.group_name || g.group_openid }}</b>
                <el-tag v-if="g.bound" size="small" type="success" effect="light">已绑定 {{ g.group_id }}</el-tag>
                <el-tag v-else size="small" type="info" effect="plain">未绑定</el-tag>
              </div>
              <div class="small muted">{{ g.ts ? fmtTime(g.ts, false) : '' }}</div>
            </div>
          </template>
          <div v-else class="empty-tip">暂无联系人资料</div>
        </div>
      </template>
    </aside>

    <input ref="fileInput" type="file" accept="image/*" multiple style="display: none" @change="onFilesPicked" />
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Search } from '@element-plus/icons-vue'
import { api } from '../api'
import UserAvatar from '../components/UserAvatar.vue'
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

// 搜索
const searchOpen = ref(false)
const searchQ = ref('')

// 右侧面板
const sideOpen = ref(window.innerWidth >= 1280)
const sideTab = ref('members')

const detail = ref<any>(null)
const pdetail = ref<any>(null)
const detailLoading = ref(false)
const annLoading = ref(false)
const annLoaded = ref(false)
const annError = ref('')
const annItems = ref<any[]>([])
const annNextCursor = ref('')
const joinLoading = ref(false)
const joinLoaded = ref(false)
const joinError = ref('')
const joinReqs = ref<any[]>([])
const joinNextCursor = ref('')
const joinActing = ref('')
const muteLoading = ref(false)
const muteState = ref<any>(null)
const officialUserLoading = ref(false)

const EMOJIS = ['😀', '😁', '😂', '🤣', '😊', '😍', '🤔', '😅', '😭', '😡', '👍', '👌', '🙏', '🤝', '👏', '🎉', '❤️', '🔥', '👀', '✅', '❌', '⚠️', '🌹', '🍉', '☕', '🤖', '💡', '📌']

const phrases = ref<string[]>([])
const newPhrase = ref('')

const status = computed(() => statusStore.status || {})
const officialOnline = computed(() => !!status.value.health?.official_online)
const onebotOnline = computed(() => !!status.value.health?.onebot_online)
const selfId = computed(() => Number(status.value.self_id || 0))
const botAvatar = computed(() => (selfId.value ? `https://q1.qlogo.cn/g?b=qq&nk=${selfId.value}&s=100` : ''))

function userAvatar(qq: any) {
  const v = String(qq ?? '').trim()
  return /^\d+$/.test(v) && v !== '0' ? `https://q1.qlogo.cn/g?b=qq&nk=${v}&s=100` : ''
}

function avatarForOpenid(openid: any) {
  const o = String(openid || '')
  if (!o) return ''
  const m = (detail.value?.members || []).find((x: any) => x.openid === o)
  return m?.avatar_url || ''
}

// ---------------- 置顶 / 会话列表 ----------------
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

async function togglePin(c: any) {
  try {
    const r = await api('/chat/pins', { method: 'POST', body: { key: c.key, pinned: !c.pinned } })
    ElMessage.success(c.pinned ? '已取消置顶' : '已置顶')
    for (const it of convs.value) it.pinned = (r.keys || []).includes(it.key)
    await loadConversations()
  } catch (e: any) {
    ElMessage.error(e?.message || '置顶操作失败')
  }
}

function selectConv(c: any) {
  active.value = c
  unread[c.key] = 0
  detail.value = null
  pdetail.value = null
  muteState.value = null
  annLoaded.value = false
  annItems.value = []
  annNextCursor.value = ''
  annError.value = ''
  joinLoaded.value = false
  joinReqs.value = []
  joinNextCursor.value = ''
  joinError.value = ''
  memberSearch.value = ''
  searchQ.value = ''
  atList.value = []
  pendingImages.value = []
  quoted.value = ''
  replyTarget.value = null
  keyboardJson.value = ''
  useMarkdown.value = false
  viaMode.value = 'auto'
  sideTab.value = c.type === 'group' ? 'members' : 'contact'
  loadHistory(true)
  if (c.type === 'group') loadGroupDetail(true)
  else loadPrivateDetail(true)
}

function toggleSearch() {
  searchOpen.value = !searchOpen.value
  if (!searchOpen.value) {
    searchQ.value = ''
    loadHistory(true)
  }
}

const onSearchInput = debounce(() => {
  if (active.value) loadHistory(true)
}, 350)

// ---------------- 历史消息 ----------------
function recordToItem(d: any) {
  const extra = d.extra || {}
  return {
    id: d.id, ts: d.created_at || d.ts, direction: d.direction, source: d.source, status: d.status,
    error: d.error || '', text: d.text_summary ?? d.text ?? '', segments: extra.segments || d.segments || null,
    sender: extra.sender || d.sender || null, mode: extra.mode || d.mode || '', label: extra.label || d.label || '',
    message_id: d.onebot_message_id ?? d.message_id ?? null, group_id: d.group_id ?? null, user_id: d.user_id ?? null,
    official_msg_id: d.official_msg_id || extra.official_msg_id || '', sender_openid: d.sender_openid || '',
    wild_message_id: d.wild_message_id || extra.wild_message_id || '',
    reply_to: d.reply_to || extra.reply_to || null,
    recalled: !!(d.recalled ?? extra.recalled), recalled_via: d.recalled_via || extra.recalled_via || '',
    scenario: d.scenario || extra.scenario || '',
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
    const r = await api('/chat/history', { query: { chat_type: c.type, target_id: c.id, limit: 50, before_id: reset ? '' : oldestId.value, q: searchQ.value.trim() } })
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
  if (!silent) detailLoading.value = true
  try {
    const r = await api('/chat/group/detail', { query: { group_id: c.id } })
    if (!active.value || active.value.key !== c.key) return
    detail.value = r
  } catch (e: any) {
    if (!silent) ElMessage.error(e?.message || '加载群详情失败')
  } finally {
    detailLoading.value = false
  }
}

async function loadPrivateDetail(silent = false) {
  const c = active.value
  if (!c || c.type !== 'private') return
  if (!silent) detailLoading.value = true
  try {
    const r = await api('/chat/private/detail', { query: { qq_id: c.id } })
    if (!active.value || active.value.key !== c.key) return
    pdetail.value = r
  } catch (e: any) {
    if (!silent) ElMessage.error(e?.message || '加载联系人资料失败')
  } finally {
    detailLoading.value = false
  }
}

function onSideTabChange(name: any) {
  if (!active.value || active.value.type !== 'group') return
  if (name === 'announces' && !annLoaded.value) loadAnnounces(true)
  if (name === 'requests' && !joinLoaded.value) loadJoinRequests(true)
  if (name === 'members') loadMuteState()
}

async function loadAnnounces(reset = true) {
  if (!active.value || active.value.type !== 'group') return
  annLoading.value = true
  annError.value = ''
  if (reset) {
    annItems.value = []
    annNextCursor.value = ''
    annLoaded.value = false
  }
  try {
    const r = await api('/chat/group/announces', { query: { group_id: active.value.id, cursor: reset ? '' : annNextCursor.value, limit: 20 } })
    if (r.ok) {
      annItems.value = reset ? (r.items || []) : [...annItems.value, ...(r.items || [])]
      annNextCursor.value = r.next_cursor || ''
      annLoaded.value = true
    } else {
      annError.value = r.error || '获取群公告失败（可能需要机器人在群内有权限或官方接口不支持）'
      annLoaded.value = true
    }
  } catch (e: any) {
    annError.value = e?.message || '获取群公告失败'
  } finally {
    annLoading.value = false
  }
}

function annTime(t: string) {
  if (!t) return ''
  const d = new Date(t)
  if (isNaN(d.getTime())) return t
  const pad = (n: number) => (n < 10 ? '0' + n : '' + n)
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

async function loadJoinRequests(reset = true) {
  if (!active.value || active.value.type !== 'group') return
  joinLoading.value = true
  joinError.value = ''
  if (reset) {
    joinReqs.value = []
    joinNextCursor.value = ''
    joinLoaded.value = false
  }
  try {
    const r = await api('/chat/group/join_requests', { query: { group_id: active.value.id, cursor: reset ? '' : joinNextCursor.value, limit: 20 } })
    if (r.ok) {
      joinReqs.value = reset ? (r.items || []) : [...joinReqs.value, ...(r.items || [])]
      joinNextCursor.value = r.next_cursor || ''
      joinLoaded.value = true
    } else {
      joinError.value = r.error || '获取入群申请失败（需要机器人是群管理员）'
      joinLoaded.value = true
    }
  } catch (e: any) {
    joinError.value = e?.message || '获取入群申请失败'
  } finally {
    joinLoading.value = false
  }
}

async function actJoin(j: any, op: 'approve' | 'decline') {
  const who = j.username || j.nickname || j.member_openid
  let reject_reason = ''
  let add_block = false
  const label = op === 'approve' ? '通过' : '拒绝'
  try {
    if (op === 'decline') {
      const r: any = await ElMessageBox.prompt(`确定拒绝 ${who} 的入群申请吗？可填写拒绝理由（可选）`, '拒绝入群申请', {
        confirmButtonText: '拒绝', cancelButtonText: '取消', inputPlaceholder: '拒绝理由（可选）',
        inputValidator: () => true, type: 'warning',
      })
      reject_reason = String(r.value || '').trim()
    } else {
      await ElMessageBox.confirm(`确定通过 ${who} 的入群申请吗？`, '通过入群申请', { confirmButtonText: '通过', cancelButtonText: '取消' })
    }
  } catch {
    return
  }
  joinActing.value = j.member_openid
  try {
    const r = await api('/chat/group/join_request_action', {
      method: 'POST',
      body: { group_id: active.value.id, member_openid: j.member_openid, op, join_request_id: j.join_request_id || undefined, reject_reason: reject_reason || undefined, add_to_member_blacklist: add_block },
    })
    ElMessage.success(r.message || `已${label}`)
    await loadJoinRequests(true)
  } catch (e: any) {
    ElMessage.error(e?.message || `${label}失败`)
  } finally {
    joinActing.value = ''
  }
}

const drawerTitle = computed(() => {
  if (!active.value) return ''
  return active.value.type === 'group' ? `群详情 · ${active.value.title}` : `联系人 · ${active.value.title}`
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
      if (muteState.value) loadMuteState()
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

// ---------------- 成员 & 群管理 ----------------
const filteredMembers = computed(() => {
  const list = detail.value?.members || []
  const kw = memberSearch.value.trim().toLowerCase()
  if (!kw) return list
  return list.filter((m: any) => `${m.nickname} ${m.card} ${m.user_id}`.toLowerCase().includes(kw))
})

const mutedMembers = computed(() => {
  if (!muteState.value || !muteState.value.ok) return []
  return Array.isArray(muteState.value.members) ? muteState.value.members : []
})

function isMuted(m: any): boolean {
  for (const x of mutedMembers.value) {
    if (!x || typeof x !== 'object') continue
    if (m.openid && x.member_openid && x.member_openid === m.openid) return true
    if (x.user_id !== undefined && String(x.user_id) === String(m.user_id)) return true
  }
  return false
}

async function loadMuteState() {
  if (!active.value || active.value.type !== 'group') return
  muteLoading.value = true
  try {
    const r = await api('/chat/group/mute_state', { query: { group_id: active.value.id } })
    muteState.value = r
  } catch (e: any) {
    muteState.value = { ok: false, error: e?.message || '查询失败', members: [] }
  } finally {
    muteLoading.value = false
  }
}

async function onMemberCommand(row: any, cmd: string) {
  if (!active.value || active.value.type !== 'group') return
  const who = `${row.card || row.nickname || ''}（${row.user_id}）`
  if (cmd === 'copy_qq') {
    await copy(String(row.user_id))
    return
  }
  if (cmd === 'openid') {
    if (row.openid) await copy(row.openid)
    return
  }
  if (cmd === 'set_card') {
    let card = ''
    try {
      const r: any = await ElMessageBox.prompt(`为 ${who} 设置群名片（留空表示清除名片）`, '设置群名片', {
        confirmButtonText: '确定', cancelButtonText: '取消', inputValue: row.card || '', inputValidator: () => true,
      })
      card = r.value ?? ''
    } catch {
      return
    }
    await memberAction(row, { action: 'set_card', card })
    return
  }
  if (cmd.startsWith('ban:')) {
    const duration = parseInt(cmd.split(':')[1], 10)
    const label = duration > 0 ? `禁言 ${duration >= 86400 ? duration / 86400 + ' 天' : duration >= 3600 ? duration / 3600 + ' 小时' : duration / 60 + ' 分钟'}` : '解除禁言'
    try {
      await ElMessageBox.confirm(`确定要对 ${who} 执行「${label}」吗？（优先走官方接口，失败自动回退野机）`, '群管理确认', { type: 'warning', confirmButtonText: '执行', cancelButtonText: '取消' })
    } catch {
      return
    }
    await memberAction(row, { action: 'ban', duration })
    return
  }
  if (cmd === 'kick') {
    try {
      await ElMessageBox.confirm(`确定要把 ${who} 移出本群吗？（不可撤销）`, '移出本群', {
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
      setTimeout(() => { loadGroupDetail(true); if (muteState.value) loadMuteState() }, 400)
    } else {
      ElMessage.error(r.error || r.message || '操作失败')
    }
  } catch (e: any) {
    ElMessage.error(e?.message || '操作失败')
  }
}

// ---------------- 官方用户信息（私聊） ----------------
const officialUserAvailable = computed(() => !!(pdetail.value && pdetail.value.official_user))

async function loadOfficialUserInfo() {
  if (!active.value || active.value.type !== 'private') return
  officialUserLoading.value = true
  try {
    const r = await api('/chat/private/user_info', { method: 'POST', body: { qq_id: active.value.id } })
    if (r.ok) {
      ElMessage.success('已获取官方用户信息')
      await loadPrivateDetail(true)
    } else {
      ElMessage.warning(r.error || '获取失败（可能需要用户与机器人为好友）')
    }
  } catch (e: any) {
    ElMessage.error(e?.message || '获取失败')
  } finally {
    officialUserLoading.value = false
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
  if (quoted.value) text = `「${quoted.value}」\n` + text
  if (text.trim()) segs.push({ type: 'text', data: { text } })
  for (const img of pendingImages.value) {
    const low = img.data.toLowerCase()
    if (low.startsWith('http://') || low.startsWith('https://')) segs.push({ type: 'image', data: { file: img.data, url: img.data } })
    else segs.push({ type: 'image', data: { file: img.data } })
  }
  if (!segs.length) return
  const body: any = { chat_type: c.type, target_id: c.id, segments: segs, via: viaMode.value }
  if (replyTarget.value && viaMode.value !== 'onebot') {
    body.reply_msg_id = replyTarget.value.id
    body.reply_label = replyTarget.value.label
  }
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

// ---------------- 撤回 ----------------
function canRecall(m: any): boolean {
  if (m.recalled) return false
  if (m.direction === 'notice') return false
  return !!(m.official_msg_id || m.wild_message_id)
}

async function recallMsg(m: any) {
  const c = active.value
  if (!c) return
  try {
    await ElMessageBox.confirm(
      m.direction === 'outbound'
        ? '确定要撤回这条消息吗？（优先走官方撤回接口，失败时尝试野机 delete_msg；官方仅支持 2 分钟内的消息）'
        : '确定要撤回这条群成员消息吗？（需要机器人是群管理员，且消息在 2 分钟内；失败时会尝试野机 delete_msg）',
      '撤回消息', { type: 'warning', confirmButtonText: '撤回', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  try {
    const r = await api('/chat/recall', { method: 'POST', body: { record_id: m.id, chat_type: c.type, target_id: c.id } })
    ElMessage.success(r.message || '已撤回')
    m.recalled = true
    m.recalled_via = r.via || ''
  } catch (e: any) {
    ElMessage.error(e?.message || '撤回失败')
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
    const r: any = await ElMessageBox.prompt('输入图片 URL（http/https，官方机器人服务器需能访问；或直接粘贴 base64:// 数据）', '添加图片链接', {
      confirmButtonText: '添加', cancelButtonText: '取消', inputPlaceholder: 'https://example.com/pic.png',
    })
    url = String(r.value || '').trim()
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
  replyTarget.value = null
  inputRef.value?.focus?.()
}

function setReply(m: any) {
  if (!m.official_msg_id) return
  const who = m.sender?.card || m.sender?.nickname || '消息'
  replyTarget.value = { id: m.official_msg_id, label: `@${who}：${shortText(m.text || '', 16)}` }
  quoted.value = ''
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

function switchToGroup(g: any) {
  const target = convs.value.find((c) => c.key === `g:${g.group_id}`)
  if (target) selectConv(target)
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
  else if (cmd === 'export') {
    const a = document.createElement('a')
    a.href = `/api/chat/export?chat_type=${encodeURIComponent(c.type)}&target_id=${encodeURIComponent(c.id)}`
    document.body.appendChild(a)
    a.click()
    document.body.removeChild(a)
    ElMessage.success('已开始导出聊天记录（txt）')
  }
}

async function copy(text: string) {
  const ok = await copyText(text)
  ok ? ElMessage.success('已复制') : ElMessage.warning('复制失败')
}

// ---------------- 展示辅助 ----------------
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

function fmtJoined(v: any) {
  if (v === undefined || v === null || v === '') return '—'
  if (typeof v === 'number') return fmtTime(v > 1e12 ? v / 1000 : v)
  const n = Date.parse(String(v))
  return isNaN(n) ? String(v) : fmtTime(n / 1000)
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

watch(() => statusStore.chatTick, () => { handleChatEvent(statusStore.chatEvents[0]) })
watch(() => statusStore.chatRecalledTick, () => {
  const ev = statusStore.chatRecalledEvents[0]
  if (!ev) return
  const m = messages.value.find((x) => x.id === ev.record_id)
  if (m) { m.recalled = true; m.recalled_via = ev.via || '' }
})
watch(searchQ, () => onSearchInput())

const refreshOnMapping = debounce(() => { loadConversations() }, 400)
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
  const params = new URLSearchParams(location.search)
  const key = params.get('key')
  const type = params.get('type')
  const id = params.get('id')
  const target = key ? convs.value.find((c) => c.key === key) : (type && id ? convs.value.find((c) => c.key === `${type === 'group' ? 'g' : 'p'}:${id}`) : null)
  if (target) selectConv(target)
})

onUnmounted(() => {
  // nothing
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
  width: 270px;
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
  gap: 9px;
  padding: 8px 6px 8px 8px;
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
.conv-item.pinned {
  background: linear-gradient(90deg, rgba(245, 158, 11, 0.10), transparent 70%);
}
.conv-item.pinned.active {
  background: var(--accent-soft);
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
.pin-btn {
  flex: none;
  width: 22px;
  height: 22px;
  padding: 0;
  color: var(--muted);
  opacity: 0;
  transition: opacity 0.12s ease;
}
.conv-item:hover .pin-btn,
.pin-btn.on {
  opacity: 1;
}
.pin-btn.on {
  color: #f59e0b;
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
.chat-search-bar {
  flex: none;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 6px 14px;
  border-bottom: 1px solid var(--border);
  background: var(--panel-2);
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
.msg-row {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
  align-items: flex-start;
}
.msg-row.out {
  justify-content: flex-end;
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
.msg-bubble.recalled {
  opacity: 0.7;
  background: transparent;
  border-style: dashed;
}
.recalled-text {
  color: var(--muted);
  font-size: 12px;
  font-style: italic;
}
.reply-line {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  color: var(--muted);
  border-left: 2px solid var(--el-color-primary);
  padding: 1px 6px;
  margin-bottom: 4px;
  background: rgba(59, 130, 246, 0.06);
  border-radius: 0 4px 4px 0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 100%;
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
.danger-link {
  color: var(--bad);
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

/* ---------- 右侧面板 ---------- */
.side-panel {
  width: 310px;
  flex: none;
  display: flex;
  flex-direction: column;
  padding: 0;
  overflow: hidden;
  min-width: 0;
}
.side-head {
  flex: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 8px 10px 14px;
  border-bottom: 1px solid var(--border);
}
.side-title {
  font-weight: 600;
  font-size: 14px;
}
.side-tabs {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.side-tabs :deep(.el-tabs__header) {
  margin: 0;
  padding: 0 8px;
  flex: none;
}
.side-tabs :deep(.el-tabs__content) {
  flex: 1;
  min-height: 0;
  overflow: hidden;
}
.side-tabs :deep(.el-tab-pane) {
  height: 100%;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.side-toolbar {
  flex: none;
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 10px 6px;
  flex-wrap: wrap;
}
.side-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 4px 10px 12px;
}
.member-list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 0 6px 10px;
}
.member-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 8px;
  border-radius: 8px;
  min-width: 0;
}
.member-row:hover {
  background: var(--panel-2);
}
.member-row.muted {
  opacity: 0.75;
}
.member-names {
  flex: 1;
  min-width: 0;
  line-height: 1.35;
}
.member-line {
  display: flex;
  align-items: center;
  gap: 4px;
  min-width: 0;
}
.m-name {
  font-size: 13px;
  font-weight: 500;
  min-width: 0;
}
.mini-tag {
  height: 17px;
  padding: 0 4px;
  font-size: 10px;
  flex: none;
}
.mute-banner {
  flex: none;
  display: flex;
  align-items: center;
  gap: 4px;
  margin: 0 10px 6px;
  padding: 4px 8px;
  font-size: 12px;
  color: var(--muted);
  border: 1px dashed var(--border);
  border-radius: 8px;
  background: var(--panel-2);
}
.info-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px 8px;
}
.info-item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 6px 8px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--panel-2);
  min-width: 0;
  font-size: 12.5px;
}
.info-item.wide {
  grid-column: 1 / -1;
}
.info-item span {
  font-size: 11px;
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
  font-size: 12.5px;
  margin: 12px 0 6px;
  display: flex;
  align-items: center;
  gap: 6px;
}
.sub-title::before {
  content: '';
  width: 3px;
  height: 12px;
  border-radius: 2px;
  background: var(--el-color-primary);
}
.side-actions {
  display: flex;
  gap: 8px;
  margin-top: 10px;
  flex-wrap: wrap;
}
.ann-card {
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--panel-2);
  padding: 8px 10px;
  margin-bottom: 8px;
}
.ann-head {
  display: flex;
  align-items: center;
  gap: 5px;
  margin-bottom: 6px;
}
.ann-head .spacer {
  flex: 1;
}
.ann-content {
  white-space: pre-wrap;
  word-break: break-word;
  font-size: 13px;
  line-height: 1.6;
}
.ann-images {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 6px;
}
.ann-img {
  width: 72px;
  height: 72px;
  border-radius: 6px;
  cursor: zoom-in;
}
.ann-foot {
  margin-top: 6px;
}
.join-card {
  display: flex;
  gap: 8px;
  align-items: flex-start;
  padding: 8px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--panel-2);
  margin-bottom: 8px;
}
.join-main {
  flex: 1;
  min-width: 0;
  line-height: 1.45;
}
.join-name {
  font-size: 13px;
  font-weight: 500;
  word-break: break-all;
}
.join-actions {
  display: flex;
  flex-direction: column;
  gap: 4px;
  flex: none;
}
.contact-head {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 10px;
}
.contact-name {
  font-size: 16px;
  font-weight: 700;
}
.official-user-box {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 8px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--panel-2);
  margin-top: 8px;
  min-width: 0;
  font-size: 13px;
}
.map-card {
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--panel-2);
  padding: 7px 9px;
  margin-bottom: 6px;
  line-height: 1.6;
  min-width: 0;
  font-size: 12.5px;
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
  gap: 5px;
  margin-bottom: 4px;
  min-width: 0;
}
.map-head .mono {
  flex: 1;
  min-width: 0;
}

@media (max-width: 1440px) {
  .conv-panel {
    width: 232px;
  }
  .side-panel {
    width: 264px;
  }
  .msg-bubble-wrap {
    max-width: 84%;
  }
  .chat-header-actions .hide-sm,
  .composer-tools .hide-sm {
    display: none;
  }
}
@media (max-width: 1100px) {
  .conv-panel {
    width: 200px;
  }
  .side-panel {
    width: 240px;
  }
}
</style>
