# nanobot 術語

## 技能與派送

**Workspace 技能**  
經操作者選定、在 nanobot workspace 中可供對話使用的一組操作指引與相關資源。

**明確呼叫**  
操作者在 nanobot 訊息中指定一個 **Workspace 技能**，讓該技能的指引進入當前回合。

**ACP 派送**  
把一項有明確範圍和權限的工作交給另一個 agent 會話執行。

## Zulip 路由

**Topic 綁定**  
私有 Stream 中一個確切的 Zulip Topic 與 nanobot **Session** 的持續對應。整個 Topic 改名可以延續同一綁定，重用舊名稱需要重新決定對應。

**Session**  
nanobot 保存與延續對話的單位。Zulip 試行中的兩個 **Topic 綁定** 各有自己的 Session。

**操作者**  
Zulip 試行中唯一獲准透過 **Topic 綁定** 發起 nanobot 回合的使用者。
