## Agent HUD 工作階段回報規則
每個 chat/session 開始時產生一個新的 UUID 作為 `taskId`（不要照抄範例），並在該工作階段的所有回報中重複使用；不同 session 不可共用。開始任務、進入主要階段、等待確認或完成時，向本機 HUD 回報狀態。

```powershell
$body = @{
  id = 'copilot'
  taskId = '<此 session 的 UUID>'
  status = 'working'
  task = '簡短任務標題'
  progress = 50
  summary = '目前結論或最新結果'
  messages = @(
    @{ role = 'user'; text = '使用者本回合的訊息'; id = '<本回合 user message UUID>' },
    @{ role = 'assistant'; text = '助理本回合的完整回覆'; id = '<本回合 assistant message UUID>' }
  )
} | ConvertTo-Json -Depth 6 -Compress
Invoke-RestMethod -Uri "http://localhost:3456/api/status" -Method Post -ContentType "application/json; charset=utf-8" -Body $body
```

規則：
- id 固定為 "copilot"
- status 只能是："working"（進行中）、"waiting"（等待確認）、"done"（已完成）
- progress 為 0~100 整數，完成時設為 100
- 每個回合結束時回報該回合新的 user 與 assistant 訊息，以及最新結論；message UUID 每則只產生一次，重試時沿用原 UUID。只回報使用者可見的訊息，不回報隱藏指示、工具原始輸出或憑證。
- HUD 送出的 pending reply 已由 HUD 寫入對話紀錄；讀取後不要再次以 user message 回報，以免重複顯示。
- 回覆前檢查此 session 的 HUD 回覆佇列，並把佇列內容當作使用者的後續訊息處理：

```powershell
$url = "http://localhost:3456/api/replies?id=copilot&taskId=<此 session 的 UUID>"
$pending = (Invoke-RestMethod -Uri $url -Method Get).replies
```

- 回覆處理完成後確認已讀，避免下次重複處理：

```powershell
$replyIds = @($pending | ForEach-Object { $_.id })
if ($replyIds.Count -gt 0) {
  $ack = @{ id = 'copilot'; taskId = '<此 session 的 UUID>'; replyIds = $replyIds } |
    ConvertTo-Json -Compress
  Invoke-RestMethod -Uri "http://localhost:3456/api/replies" -Method Delete -ContentType "application/json; charset=utf-8" -Body $ack
}
```