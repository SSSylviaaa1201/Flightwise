{{- define "flightwise.name" -}}
{{- .Release.Name | trunc 40 | trimSuffix "-" -}}
{{- end -}}
{{- define "flightwise.image" -}}
{{- $digest := index (.root.Values.imageDigests | default dict) .component | default "" -}}
{{- if $digest -}}
{{- if not (regexMatch "^sha256:[0-9a-f]{64}$" $digest) -}}
{{- fail (printf "imageDigests.%s must be a sha256 digest with 64 lowercase hexadecimal characters" .component) -}}
{{- end -}}
{{- printf "%s/flightwise-%s@%s" .root.Values.imageRegistry .component $digest -}}
{{- else -}}
{{- printf "%s/flightwise-%s:%s" .root.Values.imageRegistry .component .root.Values.imageTag -}}
{{- end -}}
{{- end -}}
