<#
  Drives the Phone Link (휴대폰과 연결) window through UI Automation for phonelink_mcp.py.
  Every step uses AutomationIds/patterns, so the user's mouse and keyboard are not used.

  -Action Send   -Number <digits> -TextFile <utf8 file>   new message to one number
  -Action Open   -Name <photo file name>                    open a photo in the viewer (caches a ~2000px copy)
  -Action Back                                              leave the photo viewer for the gallery
  -Action Delete -Name <photo file name>                    delete that photo from the phone (confirms the dialog)
  Result: one JSON object written to -ResultFile.
#>
param(
    [Parameter(Mandatory)][int64]$Hwnd,
    [Parameter(Mandatory)][ValidateSet('Send', 'Open', 'Back', 'Delete')][string]$Action,
    [string]$Number, [string]$TextFile, [string]$Name,
    [Parameter(Mandatory)][string]$ResultFile
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
Add-Type -Namespace PL -Name Win32 -MemberDefinition @'
[DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
[DllImport("user32.dll")] public static extern IntPtr FindWindowEx(IntPtr p, IntPtr a, string c, string t);
'@

$A = [System.Windows.Automation.AutomationElement]
$Desc = [System.Windows.Automation.TreeScope]::Descendants
$root = $A::FromHandle([IntPtr]$Hwnd)

function Done($ok, $message, $extra) {
    $o = @{ ok = $ok; message = $message }
    if ($extra) { $o += $extra }
    [IO.File]::WriteAllText($ResultFile, ($o | ConvertTo-Json -Compress), (New-Object Text.UTF8Encoding $false))
    exit 0
}
function Cond($prop, $value) { New-Object System.Windows.Automation.PropertyCondition($prop, $value) }
function Wait-Element($condition, [int]$ms = 5000, $scope = $root) {
    $deadline = [DateTime]::Now.AddMilliseconds($ms)
    do {
        $e = $scope.FindFirst($Desc, $condition)
        if ($e) { return $e }
        Start-Sleep -Milliseconds 150
    } while ([DateTime]::Now -lt $deadline)
    return $null
}
function ById($id, [int]$ms = 5000) { Wait-Element (Cond $A::AutomationIdProperty $id) $ms }
function Invoke-El($e) { $e.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke() }
function Select-Tab($id) {
    $tab = ById $id
    if (-not $tab) { Done $false "휴대폰과 연결 화면에서 탭($id)을 찾지 못했습니다." }
    $tab.GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern).Select()
    Start-Sleep -Milliseconds 800
}
function Digits($s) {
    $d = ($s -replace '\D', '')
    if ($d.StartsWith('82') -and $d.Length -gt 9) { $d = '0' + $d.Substring(2) }
    return $d
}
function Press-Enter {
    # WinUI 3 reads keys from its input-site child window; a posted Enter reaches the focused control.
    $bridge = [PL.Win32]::FindWindowEx([IntPtr]$Hwnd, [IntPtr]::Zero, 'Microsoft.UI.Content.DesktopChildSiteBridge', $null)
    $site = [PL.Win32]::FindWindowEx($bridge, [IntPtr]::Zero, 'InputSiteWindowClass', $null)
    [PL.Win32]::PostMessage($site, 0x100, [IntPtr]0x0D, [IntPtr]0x001C0001) | Out-Null
    Start-Sleep -Milliseconds 50
    [PL.Win32]::PostMessage($site, 0x101, [IntPtr]0x0D, [IntPtr]0xC01C0001) | Out-Null
}
function Find-Photo($fileName) {
    # The gallery is virtualized: scroll until the item for this file is realized.
    $c = Cond $A::NameProperty $fileName
    $item = Wait-Element $c 2500
    if ($item) { return $item }
    $viewer = ById 'PhotoScrollViewer' 3000
    if (-not $viewer) { return $null }
    $scroll = $viewer.GetCurrentPattern([System.Windows.Automation.ScrollPattern]::Pattern)
    for ($p = 0; $p -le 100; $p += 2) {
        $scroll.SetScrollPercent(-1, $p)
        Start-Sleep -Milliseconds 250
        $item = $viewer.FindFirst($Desc, $c)
        if ($item) { return $item }
    }
    return $null
}
function Back-ToGallery {
    $back = Wait-Element (Cond $A::NameProperty '사진으로 돌아가기') 1500
    if ($back) { Invoke-El $back; Start-Sleep -Milliseconds 500 }
}
function Open-Photo($fileName) {
    Select-Tab 'MediaNodeAutomationId'
    $back = Wait-Element (Cond $A::NameProperty '사진으로 돌아가기') 500
    if ($back) { Invoke-El $back; Start-Sleep -Milliseconds 800 }
    $item = Find-Photo $fileName
    if (-not $item) { Done $false "휴대폰과 연결 사진 탭에서 '$fileName' 을 찾지 못했습니다(최근 2,000장 안에 있는지 확인)." }
    Invoke-El $item
    if (-not (ById 'AppBarDeleteButton' 8000)) { Done $false '사진 보기 화면이 열리지 않았습니다.' }
}

switch ($Action) {
    'Send' {
        $text = [IO.File]::ReadAllText($TextFile, [Text.Encoding]::UTF8)
        $want = Digits $Number
        Select-Tab 'MessagingNodeAutomationId'
        Invoke-El (ById 'NewMessageButton')
        $toCond = New-Object System.Windows.Automation.AndCondition((Cond $A::NameProperty '받는 사람'), (Cond $A::ControlTypeProperty ([System.Windows.Automation.ControlType]::Edit)))
        $to = Wait-Element $toCond 5000
        if (-not $to) { Done $false '새 메시지 화면의 받는 사람 칸을 찾지 못했습니다.' }
        $to.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).SetValue($Number)
        Start-Sleep -Milliseconds 900
        $to.SetFocus()
        Start-Sleep -Milliseconds 200
        Press-Enter
        Start-Sleep -Milliseconds 1200
        if ($to.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).Current.Value) {
            Done $false "받는 사람($Number)이 확정되지 않았습니다. 번호를 확인하세요."
        }
        # Committing a number that already has a thread swaps in that conversation view and
        # recreates the input box, so wait for the box that names this recipient.
        $box = $null
        for ($i = 0; $i -lt 25 -and -not $box; $i++) {
            Start-Sleep -Milliseconds 200
            $candidate = $root.FindFirst($Desc, (Cond $A::AutomationIdProperty 'InputTextBox'))
            if ($candidate -and (Digits $candidate.Current.Name).Contains($want)) { $box = $candidate }
        }
        if (-not $box) {
            # New number without a thread: the committed recipient chip must show exactly this number.
            $pane = ById 'ConversationPane' 2000
            $chips = @($pane.FindAll($Desc, [System.Windows.Automation.Condition]::TrueCondition) |
                Where-Object { $_.Current.Name -and (Digits $_.Current.Name) -eq $want })
            if ($chips.Count -eq 0) { Done $false "받는 사람에 $Number 가 확인되지 않아 보내지 않았습니다." }
            $box = ById 'InputTextBox'
        }
        $typed = ''
        for ($try = 0; $try -lt 3 -and ($typed -replace '\r', '') -ne ($text -replace '\r', ''); $try++) {
            $box.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).SetValue($text)
            Start-Sleep -Milliseconds 500
            $typed = $box.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).Current.Value
        }
        if (($typed -replace '\r', '') -ne ($text -replace '\r', '')) {
            $box.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).SetValue('')
            Done $false '입력란에 메시지가 정확히 들어가지 않아 보내지 않았습니다.' @{ expected = $text; typed = $typed }
        }
        $send = ById 'SendMessageButton'
        if (-not $send.Current.IsEnabled) { Done $false '보내기 버튼이 비활성 상태입니다(휴대폰 연결 상태 확인).' }
        Invoke-El $send
        Start-Sleep -Milliseconds 2000
        if ($box.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).Current.Value) {
            Done $false '보내기 후에도 입력란에 글이 남아 있습니다. 휴대폰과 연결 창을 확인하세요.'
        }
        Done $true "$Number 에게 메시지를 보냈습니다."
    }
    'Open' {
        # Stay in the viewer: leaving it cancels the high-quality download. The caller sends Back later.
        Open-Photo $Name
        Done $true "'$Name' 을 열었습니다."
    }
    'Back' {
        Back-ToGallery
        Done $true '사진 목록으로 돌아갔습니다.'
    }
    'Delete' {
        Open-Photo $Name
        Invoke-El (ById 'AppBarDeleteButton')
        $permission = Wait-Element (Cond $A::AutomationIdProperty 'DeletePhotosPermissionDialog') 300
        $confirm = Wait-Element (Cond $A::AutomationIdProperty 'PrimaryButton') 6000
        if (-not $confirm -or $confirm.Current.Name -notmatch '삭제') {
            # Leave nothing half-open: dismiss whatever dialog appeared.
            foreach ($id in 'CloseButton', 'SecondaryButton') {
                $b = Wait-Element (Cond $A::AutomationIdProperty $id) 300
                if ($b) { Invoke-El $b; break }
            }
            if ($permission -and -not $permission.Current.IsOffscreen) {
                Done $false '휴대폰에서 사진 삭제 권한을 먼저 허용해야 합니다. 휴대폰과 연결 앱에 뜬 안내를 따라 휴대폰에서 허용한 뒤 다시 시도하세요.'
            }
            Done $false '삭제 확인 창을 확인하지 못해 취소했습니다. 아무것도 지우지 않았습니다.'
        }
        Invoke-El $confirm
        Start-Sleep -Milliseconds 3000
        # The viewer moves on to the next photo; leave it so a stray click cannot delete that one too.
        Back-ToGallery
        Done $true "'$Name' 삭제를 요청했습니다." @{ confirmButton = $confirm.Current.Name }
    }
}
