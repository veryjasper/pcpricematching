# Windows 11 一鍵本機截圖工具（階段二 3C 先導 18 頁：SSD / GaN / 螢幕 / 路由器 / 行動電源 / USB-C 快充線）
param([switch]$Force)
$ErrorActionPreference = 'Continue'
$dateStr = Get-Date -Format 'yyyyMMdd'
$outDir = Join-Path $PSScriptRoot ('screenshots_phase2_' + $dateStr)
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
$edgeCandidates = @('C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe','C:\Program Files\Microsoft\Edge\Application\msedge.exe','C:\Program Files\Google\Chrome\Application\chrome.exe')
$browser = $edgeCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $browser) { Write-Host '找不到 Edge 或 Chrome。' -ForegroundColor Red; exit 1 }
$targets = @(
    @{ id='P2-1a'; src='Kingston官網'; url='https://www.kingston.com/tw/ssd/nv3-nvme-pcie-ssd' }
    @{ id='P2-1b'; src='TomsHardware'; url='https://www.tomshardware.com/pc-components/ssds/kingston-nv3-ssd-review' }
    @{ id='P2-1c'; src='良興'; url='https://www.eclife.com.tw/SSD/moreinfo_208126.htm' }
    @{ id='P2-2a'; src='Innergie官網'; url='https://innergie.com/tw/product/c6duo-67w-dual-usb-c-power-adapter-fold/' }
    @{ id='P2-2b'; src='PChome摺疊版'; url='https://24h.pchome.com.tw/prod/DYBA18-A900I3J63' }
    @{ id='P2-2c'; src='PChome轉換版'; url='https://24h.pchome.com.tw/prod/DYBA18-A900JRYAV' }
    @{ id='P2-3a'; src='MSI官網介面'; url='https://tw.msi.com/Monitor/MAG-274QF/Specification' }
    @{ id='P2-3b'; src='MSI官網色彩'; url='https://tw.msi.com/Monitor/MAG-274QF/Specification' }
    @{ id='P2-3c'; src='PChome螢幕'; url='https://24h.pchome.com.tw/prod/DSABRH-A900J2OZL' }
    @{ id='P2-4a'; src='TPLink官網'; url='https://www.tp-link.com/tw/support/download/archer-ax55/' }
    @{ id='P2-4b'; src='OpenWrt'; url='https://openwrt.org/toh/tp-link/archer_ax55_v1' }
    @{ id='P2-4c'; src='PChome路由器'; url='https://24h.pchome.com.tw/prod/DRAN09-A900BRAKO' }
    @{ id='P2-5a'; src='小米官網'; url='https://www.mi.com/tw/product/xiaomi-power-bank-10000mah-22w-lite/specs/' }
    @{ id='P2-5b'; src='PChome行電款式'; url='https://24h.pchome.com.tw/prod/DYAO44-A900I2UY0' }
    @{ id='P2-5c'; src='PChome行電容量'; url='https://24h.pchome.com.tw/prod/DYAO44-A900I2UY0' }
    @{ id='P2-6a'; src='POLYWELL官網'; url='https://shop.polywell.com.tw/SalePage/Index/11297408' }
    @{ id='P2-6b'; src='PChome線長'; url='https://24h.pchome.com.tw/prod/DCACAQ-A900FMLJC' }
    @{ id='P2-6c'; src='PChome效能'; url='https://24h.pchome.com.tw/prod/DCACAQ-A900FMLJC' }
)
$i = 0
$okCount = 0
$skipCount = 0
$failed = @()
foreach ($t in $targets) {
    $i++
    $file = Join-Path $outDir "$($t.id)_$($t.src)_$dateStr.png"
    if ((-not $Force) -and (Test-Path $file) -and ((Get-Item $file).Length -ge 15360)) {
        $skipCount++
        Write-Host "[$i/$($targets.Count)] 已存在有效圖，略過：$($t.id) ($($t.src))" -ForegroundColor DarkGray
        continue
    }
    Write-Host "[$i/$($targets.Count)] 截圖中：$($t.id) ($($t.src))..." -ForegroundColor Yellow
    & $browser --headless=new --disable-gpu --window-size=1440,3800 --virtual-time-budget=9000 --screenshot="$file" "$($t.url)" 2>$null
    if ((-not (Test-Path $file)) -or ((Get-Item $file).Length -lt 15360)) {
        Write-Host "  -> 檔案過小或失敗，以 15 秒等待重試一次..." -ForegroundColor Magenta
        & $browser --headless=new --disable-gpu --window-size=1440,3800 --virtual-time-budget=15000 --screenshot="$file" "$($t.url)" 2>$null
    }
    if ((Test-Path $file) -and ((Get-Item $file).Length -ge 15360)) {
        $okCount++
    } else {
        $failed += "$($t.id) ($($t.src))"
    }
}
Write-Host "全部 18 頁 處理完成！成功：$okCount｜略過既有：$skipCount｜需人工補截：$($failed.Count)" -ForegroundColor Cyan
if ($failed.Count -gt 0) {
    Write-Host ("需人工開啟補截項目：" + ($failed -join ", ")) -ForegroundColor Red
}
Write-Host '接著可雙擊 01_工程核心\一鍵驗算截圖與產出證據清冊.bat 自動計算 SHA-256 與進度。' -ForegroundColor Cyan
Invoke-Item $outDir
