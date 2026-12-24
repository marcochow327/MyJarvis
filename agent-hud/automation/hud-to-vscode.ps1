#requires -Version 5.1

param(
  [Parameter(Mandatory = $true)]
  [string]$PromptFile
)

$ErrorActionPreference = 'Stop'

try {
  $prompt = [System.IO.File]::ReadAllText($PromptFile, [System.Text.Encoding]::UTF8).Trim()
  if (-not $prompt) {
    throw 'The HUD reply is empty'
  }

  Add-Type -AssemblyName UIAutomationClient
  Add-Type -AssemblyName UIAutomationTypes
  Add-Type -AssemblyName System.Windows.Forms
  Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;

public static class AgentHudNativeWindow {
    [DllImport("user32.dll")]
    public static extern bool SetForegroundWindow(IntPtr windowHandle);

    [DllImport("user32.dll")]
    public static extern IntPtr GetForegroundWindow();
}
'@

  $targetWindows = @(
    Get-Process -Name Code -ErrorAction SilentlyContinue |
      Where-Object {
        $_.MainWindowHandle -ne [IntPtr]::Zero -and
        $_.MainWindowTitle -like '*agent-hud*'
      }
  )
  if ($targetWindows.Count -ne 1) {
    throw 'Keep exactly one agent-hud VS Code window open'
  }

  $windowHandle = [IntPtr]$targetWindows[0].MainWindowHandle
  if ([AgentHudNativeWindow]::GetForegroundWindow() -ne $windowHandle) {
    [void][AgentHudNativeWindow]::SetForegroundWindow($windowHandle)
    $focusDeadline = (Get-Date).AddSeconds(3)
    while ([AgentHudNativeWindow]::GetForegroundWindow() -ne $windowHandle -and
           (Get-Date) -lt $focusDeadline) {
      Start-Sleep -Milliseconds 50
    }
  }
  if ([AgentHudNativeWindow]::GetForegroundWindow() -ne $windowHandle) {
    throw 'Could not focus the agent-hud VS Code window'
  }

  $root = [System.Windows.Automation.AutomationElement]::FromHandle($windowHandle)
  $tabCondition = [System.Windows.Automation.PropertyCondition]::new(
    [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
    [System.Windows.Automation.ControlType]::TabItem
  )
  $tabs = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, $tabCondition)
  $chatTab = $null
  foreach ($candidate in $tabs) {
    if ($candidate.Current.Name -like 'Chat*') {
      $chatTab = $candidate
      break
    }
  }
  if ($null -eq $chatTab) {
    throw 'Could not find a VS Code Chat tab; open Copilot Chat first'
  }

  $selectionPattern = $chatTab.GetCurrentPattern(
    [System.Windows.Automation.SelectionItemPattern]::Pattern
  )
  $selectionPattern.Select()
  $chatTab.SetFocus()
  Start-Sleep -Milliseconds 150

  $editCondition = [System.Windows.Automation.PropertyCondition]::new(
    [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
    [System.Windows.Automation.ControlType]::Edit
  )
  $chatInput = $null
  for ($attempt = 0; $attempt -lt 20 -and $null -eq $chatInput; $attempt++) {
    $edits = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, $editCondition)
    foreach ($candidate in $edits) {
      $name = $candidate.Current.Name
      $helpText = ''
      try {
        $helpText = $candidate.Current.HelpText
      } catch {
        $helpText = ''
      }
      if ($name -like '*Chat with Copilot*' -or $helpText -like '*Chat with Copilot*') {
        $chatInput = $candidate
        break
      }
    }
    if ($null -eq $chatInput) {
      Start-Sleep -Milliseconds 100
    }
  }
  if ($null -eq $chatInput) {
    throw 'Could not find the Copilot Chat input; no message was sent'
  }

  $chatInput.SetFocus()
  Start-Sleep -Milliseconds 200
  $savedClipboard = [System.Windows.Forms.Clipboard]::GetDataObject()
  try {
    [System.Windows.Forms.Clipboard]::SetText($prompt)
    [System.Windows.Forms.SendKeys]::SendWait('^v')
    Start-Sleep -Milliseconds 300
    [System.Windows.Forms.SendKeys]::SendWait('{ENTER}')
    Start-Sleep -Milliseconds 300
  } finally {
    if ($null -ne $savedClipboard) {
      [System.Windows.Forms.Clipboard]::SetDataObject($savedClipboard, $true)
    } else {
      [System.Windows.Forms.Clipboard]::Clear()
    }
  }
} catch {
  [Console]::Error.WriteLine($_.Exception.Message)
  exit 1
}
