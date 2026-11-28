# Windows 11 一鍵本機截圖工具（階段一 31 頁完整版：100% 對應階段一複核卡 26 列＋5 筆延伸佐證頁）
param([switch]$Force)
$ErrorActionPreference = 'Continue'
$dateStr = Get-Date -Format 'yyyyMMdd'
$outDir = Join-Path $PSScriptRoot ('screenshots_' + $dateStr)
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
$edgeCandidates = @('C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe','C:\Program Files\Microsoft\Edge\Application\msedge.exe','C:\Program Files\Google\Chrome\Application\chrome.exe')
$browser = $edgeCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $browser) { Write-Host '找不到 Edge 或 Chrome。' -ForegroundColor Red; exit 1 }
$targets = @(
    @{ id='8f'; src='Yahoo'; url='https://tw.buy.yahoo.com/gdsale/Acer-%E5%AE%8F%E7%A2%81-Nitro-N50-656-%E5%8D%81%E5%9B%9B%E4%BB%A310%E6%A0%B8%E7%8D%A8%E9%A1%AF%E6%A1%8C%E4%B8%8A%E5%9E%8B%E9%9B%BB%E8%85%A6-i5-14400F-16GB-11768409.html' }
    @{ id='2a'; src='燦坤'; url='https://www.tk3c.com/product/270802' }
    @{ id='2b'; src='PChome'; url='https://24h.pchome.com.tw/prod/DHAGIN-1900KDLMU' }
    @{ id='2c'; src='HP體驗店'; url='https://www.hp-store.com.tw/products/omnibook-3-ai-14-ht0135tu' }
    @{ id='2d'; src='momo'; url='https://www.momoshop.com.tw/product/15541317' }
    @{ id='5a'; src='欣亞'; url='https://www.sinya.com.tw/prod/226560' }
    @{ id='5b'; src='HP體驗店'; url='https://www.hp-store.com.tw/products/omnibook-3-ai-14-ht0135tu' }
    @{ id='6a'; src='PChome'; url='https://24h.pchome.com.tw/prod/DHABH6-A900JJQ31' }
    @{ id='1a'; src='LenovoPSREF'; url='https://psref.lenovo.com/Detail/IdeaPad_Slim_3_15AMN8?M=82XQ01YFTW' }
    @{ id='1b'; src='LenovoPSREF'; url='https://psref.lenovo.com/Detail/IdeaPad_Slim_3_15AMN8?M=82XQ01H3TW' }
    @{ id='6b'; src='Acer官網'; url='https://www.acer.com/tw-zh/laptops/swift/swift-go-14-ai-intel/pdp/UN.JNBTA.001' }
    @{ id='10a'; src='燦坤'; url='https://www.tk3c.com/product/271657' }
    @{ id='10b'; src='Acer商城'; url='https://store.acer.com/zh-tw/xc-1860-512g' }
    @{ id='10c'; src='Yahoo'; url='https://tw.buy.yahoo.com/gdsale/Acer-%E5%AE%8F%E7%A2%81-Aspire-XC-1860-%E6%A1%8C%E4%B8%8A%E5%9E%8B%E9%9B%BB%E8%85%A6-CU5-225-16GB-512GB-12219597.html' }
    @{ id='8a'; src='Acer商城'; url='https://store.acer.com/zh-tw/n50-656-1' }
    @{ id='8a'; src='燦坤佐證'; url='https://www.tk3c.com/product/271492' }
    @{ id='8b'; src='momo'; url='https://www.momoshop.com.tw/product/14612747' }
    @{ id='8c'; src='Acer官網'; url='https://www.acer.com/tw-zh/desktops-and-all-in-ones/nitro-desktops/nitro-50/pdp/DG.E3UTA.001' }
    @{ id='8d'; src='Acer官網'; url='https://www.acer.com/tw-zh/desktops-and-all-in-ones/nitro-desktops/nitro-50/pdp/UD.E3UTA.00E' }
    @{ id='8e'; src='PChome'; url='https://24h.pchome.com.tw/prod/DSAAJN-A900KDPUT' }
    @{ id='4a'; src='MSI官網DDR'; url='https://tw.msi.com/Laptop/Cyborg-15-C13WX/Specification' }
    @{ id='4b'; src='MSI官網M2'; url='https://tw.msi.com/Laptop/Cyborg-15-C13WX/Specification' }
    @{ id='4c'; src='PChomeSP5'; url='https://24h.pchome.com.tw/prod/DHABGR-A900KKWK6' }
    @{ id='4d'; src='PChome原裝'; url='https://24h.pchome.com.tw/prod/DHABGR-A900KNJ1G' }
    @{ id='9a'; src='MSI官網'; url='https://tw.msi.com/Desktop/MAG-Infinite-S-AI-2nd/Specification' }
    @{ id='9b'; src='Costco'; url='https://www.costco.com.tw/Digital-Mobile/Laptops-Computers/Desktops-Computers/MSI-MAG-Infinite-S-AI-Gaming-Desktop-2-014TW-Black/p/162976' }
    @{ id='9c'; src='燦坤'; url='https://www.tk3c.com/product/274553' }
    @{ id='8e'; src='momo佐證'; url='https://www.momoshop.com.tw/product/14607293' }
    @{ id='8e'; src='sunvok佐證'; url='https://sunvok.cyberbiz.co/products/m85425858-20260123131857' }
    @{ id='3a'; src='燦坤備案'; url='https://www.tk3c.com/product/273891' }
    @{ id='4e'; src='Costco備案'; url='https://www.costco.com.tw/Digital-Mobile/Laptops-Computers/Laptops/MSI-Cyborg-15-156-inch-Gaming-Laptop-C13WE-083TWNN/p/160439' }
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
Write-Host "全部 31 頁 處理完成！成功：$okCount｜略過既有：$skipCount｜需人工補截：$($failed.Count)" -ForegroundColor Cyan
if ($failed.Count -gt 0) {
    Write-Host ("需人工開啟補截項目：" + ($failed -join ", ")) -ForegroundColor Red
}
Write-Host '接著可雙擊 01_工程核心\一鍵驗算截圖與產出證據清冊.bat 自動計算 SHA-256 與進度。' -ForegroundColor Cyan
Invoke-Item $outDir
