Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$form = New-Object System.Windows.Forms.Form
$form.Text = 'Crystal Platform — локальный PostgreSQL'
$form.Size = New-Object System.Drawing.Size(560, 210)
$form.StartPosition = 'CenterScreen'
$form.TopMost = $true
$form.FormBorderStyle = 'FixedDialog'
$form.MaximizeBox = $false
$form.MinimizeBox = $false

$label = New-Object System.Windows.Forms.Label
$label.Text = "Введите пароль postgres для 127.0.0.1:5434.`nОн сохранится только в вашем локальном pgpass.conf."
$label.Location = New-Object System.Drawing.Point(18, 18)
$label.Size = New-Object System.Drawing.Size(510, 45)
$form.Controls.Add($label)

$passwordBox = New-Object System.Windows.Forms.TextBox
$passwordBox.Location = New-Object System.Drawing.Point(20, 72)
$passwordBox.Size = New-Object System.Drawing.Size(505, 24)
$passwordBox.UseSystemPasswordChar = $true
$form.Controls.Add($passwordBox)

$saveButton = New-Object System.Windows.Forms.Button
$saveButton.Text = 'Сохранить локально'
$saveButton.Location = New-Object System.Drawing.Point(280, 116)
$saveButton.Size = New-Object System.Drawing.Size(145, 30)
$saveButton.Add_Click({
    if ([string]::IsNullOrWhiteSpace($passwordBox.Text)) { return }
    $folder = Join-Path $env:APPDATA 'postgresql'
    [System.IO.Directory]::CreateDirectory($folder) | Out-Null
    $path = Join-Path $folder 'pgpass.conf'
    $existing = @()
    if ([System.IO.File]::Exists($path)) {
        $existing = @([System.IO.File]::ReadAllLines($path) | Where-Object {
            -not $_.StartsWith('127.0.0.1:5434:postgres:postgres:')
        })
    }
    $escaped = $passwordBox.Text.Replace('\', '\\').Replace(':', '\:')
    $entry = '127.0.0.1:5434:postgres:postgres:' + $escaped
    [System.IO.File]::WriteAllLines(
        $path, [string[]]($existing + $entry), (New-Object System.Text.UTF8Encoding($false))
    )
    $passwordBox.Clear()
    $form.Close()
})
$form.Controls.Add($saveButton)

$cancelButton = New-Object System.Windows.Forms.Button
$cancelButton.Text = 'Отмена'
$cancelButton.Location = New-Object System.Drawing.Point(435, 116)
$cancelButton.Size = New-Object System.Drawing.Size(90, 30)
$cancelButton.Add_Click({ $passwordBox.Clear(); $form.Close() })
$form.Controls.Add($cancelButton)
$form.AcceptButton = $saveButton
$form.CancelButton = $cancelButton
$form.Add_Shown({ $passwordBox.Focus() })
[void]$form.ShowDialog()
