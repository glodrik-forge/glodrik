{{- /*
SPDX-FileCopyrightText: 2026 René Koch
SPDX-License-Identifier: AGPL-3.0-or-later
*/ -}}

{{- define "glodrik.jobsNamespace" -}}
{{- .Values.jobsNamespace | default (printf "%s-jobs" .Release.Namespace) -}}
{{- end -}}

{{- define "glodrik.tag" -}}
{{- .Values.images.tag | default .Chart.AppVersion -}}
{{- end -}}

{{- define "glodrik.image" -}}
{{- printf "%s/glodrik-%s:%s" .root.Values.images.registry .name (include "glodrik.tag" .root) -}}
{{- end -}}

{{- define "glodrik.openshift" -}}
{{- if kindIs "bool" .Values.openshift -}}
{{- .Values.openshift -}}
{{- else -}}
{{- .Capabilities.APIVersions.Has "route.openshift.io/v1" -}}
{{- end -}}
{{- end -}}

{{- define "glodrik.host" -}}
{{- required "url: Glodrik's address for users (https://glodrik.example.com)" .Values.url | urlParse | dig "host" "" | splitList ":" | first -}}
{{- end -}}

{{- define "glodrik.labels" -}}
app.kubernetes.io/name: {{ .name }}
app.kubernetes.io/instance: {{ .root.Release.Name }}
app.kubernetes.io/part-of: glodrik
app.kubernetes.io/version: {{ include "glodrik.tag" .root | quote }}
app.kubernetes.io/managed-by: {{ .root.Release.Service }}
{{- end -}}

{{- define "glodrik.selector" -}}
app.kubernetes.io/name: {{ .name }}
app.kubernetes.io/instance: {{ .root.Release.Name }}
{{- end -}}

{{- /* The pod's and its containers' security: no root, no capabilities, the default seccomp profile. */ -}}
{{- define "glodrik.podSecurity" -}}
runAsNonRoot: true
seccompProfile:
  type: RuntimeDefault
{{- if ne (include "glodrik.openshift" .) "true" }}
runAsUser: {{ .Values.uid }}
runAsGroup: {{ .Values.uid }}
fsGroup: {{ .Values.uid }}
{{- end }}
{{- end -}}

{{- define "glodrik.containerSecurity" -}}
allowPrivilegeEscalation: false
capabilities:
  drop: [ALL]
{{- end -}}

{{- define "glodrik.storageClass" -}}
{{- if . }}
storageClassName: {{ . }}
{{- end }}
{{- end -}}

{{- define "glodrik.databaseSecret" -}}
{{- if .Values.postgresql.enabled }}glodrik{{ else }}{{ required "postgresql.existingSecret: a Secret with database-url" .Values.postgresql.existingSecret }}{{ end -}}
{{- end -}}

{{- define "glodrik.valkeySecret" -}}
{{- if .Values.valkey.enabled }}glodrik{{ else }}{{ required "valkey.existingSecret: a Secret with valkey-url" .Values.valkey.existingSecret }}{{ end -}}
{{- end -}}

{{- define "glodrik.apiEnv" -}}
- {name: GLODRIK_URL, value: {{ .Values.url | quote }}}
- {name: GLODRIK_CA_KEY, value: /etc/glodrik/ca/user_ca}
- {name: GLODRIK_MANAGEMENT_EE, value: {{ .Values.images.managementEE | default (include "glodrik.image" (dict "name" "management-ee" "root" .)) | quote }}}
- {name: GLODRIK_LIBRARY_DIR, value: /var/lib/glodrik/library}
- name: GLODRIK_DATABASE_URL
  valueFrom: {secretKeyRef: {name: {{ include "glodrik.databaseSecret" . }}, key: database-url}}
- name: GLODRIK_VALKEY_URL
  valueFrom: {secretKeyRef: {name: {{ include "glodrik.valkeySecret" . }}, key: valkey-url}}
- name: GLODRIK_WORKER_TOKEN
  valueFrom: {secretKeyRef: {name: glodrik, key: worker-token}}
- name: GLODRIK_SECRET_KEY
  valueFrom: {secretKeyRef: {name: glodrik, key: secret-key}}
{{- end -}}

{{- define "glodrik.apiMounts" -}}
- {name: ca, mountPath: /etc/glodrik/ca, readOnly: true}
- {name: library, mountPath: /var/lib/glodrik/library}
{{- end -}}

{{- define "glodrik.apiVolumes" -}}
- name: ca
  secret:
    secretName: glodrik
    defaultMode: 0440
    items:
      - {key: ca-key, path: user_ca}
- name: library
  persistentVolumeClaim:
    claimName: glodrik-library
{{- end -}}
