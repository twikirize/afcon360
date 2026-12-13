$repo = 'C:\Users\OBED\Desktop\afcon360-user-dev'
Set-Location $repo
$base = 'origin/feat/native-user-app-integration-20261108'

$branches = git for-each-ref --format='%(refname:short)' refs/heads |
    Where-Object { $_ -ne 'main' -and $_ -ne 'feat/native-user-app-integration-20261108' }

foreach ($b in $branches) {
    $diff = @(git diff --name-only $base $b -- mobile | Where-Object { $_ })
    $bt = @(git log --name-only --pretty=format: "$base..$b" -- mobile | Where-Object { $_ } | Sort-Object -Unique)
    $ct = @(git log --name-only --pretty=format: "$b..$base" -- mobile | Where-Object { $_ } | Sort-Object -Unique)

    $branchOnly = @($diff | Where-Object { $bt -contains $_ -and $ct -notcontains $_ })
    $canonOnly  = @($diff | Where-Object { $ct -contains $_ -and $bt -notcontains $_ })
    $both       = @($diff | Where-Object { $bt -contains $_ -and $ct -contains $_ })
    $neither    = @($diff | Where-Object { $bt -notcontains $_ -and $ct -notcontains $_ })

    "{0,-50} differ={1,-4} branchOnly={2,-4} canonOnly={3,-4} both={4,-4} unexplained={5}" -f `
        $b, $diff.Count, $branchOnly.Count, $canonOnly.Count, $both.Count, $neither.Count

    if ($branchOnly.Count -gt 0) {
        foreach ($f in $branchOnly) { "      branch-only: $f" }
    }
}
