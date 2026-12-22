$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Speech
$s=New-Object System.Speech.Synthesis.SpeechSynthesizer
$b=New-Object System.IO.MemoryStream
try {
    $line=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::ReadLine()))
    $lang=if($env:JT_QA_KO -eq '1'){'ko'}else{'en'}
    $v=$s.GetInstalledVoices()|Where-Object {$_.Enabled -and $_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq $lang}|Select-Object -First 1
    if(!$v){throw 'missing voice'}
    $s.SelectVoice($v.VoiceInfo.Name)
    $fmt=[System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(24000,[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,[System.Speech.AudioFormat.AudioChannel]::Mono)
    $s.SetOutputToAudioStream($b,$fmt)
    $s.Speak($line)
    $s.SetOutputToNull()
    [Console]::WriteLine([Convert]::ToBase64String($b.ToArray()))
} finally {
    $s.Dispose()
    $b.Dispose()
}
