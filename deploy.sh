#!/usr/bin/env bash
set -euo pipefail

PROJECT_ID="${GOOGLE_CLOUD_PROJECT:-$(gcloud config get-value project 2>/dev/null || true)}"
REGION="${REGION:-europe-west1}"
SERVICE_NAME="${SERVICE_NAME:-model-change-check}"
# Dedicated least-privilege runtime service account (grant only roles/aiplatform.user).
SERVICE_ACCOUNT="${SERVICE_ACCOUNT:-model-change-check-sa@${PROJECT_ID}.iam.gserviceaccount.com}"
MAX_INSTANCES="${MAX_INSTANCES:-3}"
CONCURRENCY="${CONCURRENCY:-4}"

if [[ -z "${PROJECT_ID}" ]]; then
  echo "Set GOOGLE_CLOUD_PROJECT or run 'gcloud config set project <ID>'." >&2
  exit 1
fi

if [[ ! "${PROJECT_ID}" =~ ^[a-z][a-z0-9-]{4,28}[a-z0-9]$ ]]; then
  echo "Invalid GCP PROJECT_ID: ${PROJECT_ID}" >&2
  exit 1
fi

# Use '@' as gcloud's --set-env-vars delimiter so comma-separated MCC_ALLOWED_HOSTS cannot collide/inject.
ENV_VARS="GOOGLE_CLOUD_PROJECT=${PROJECT_ID}"
if [[ -n "${MCC_ALLOWED_HOSTS:-}" ]]; then
  if [[ "${MCC_ALLOWED_HOSTS}" == *"@"* || "${MCC_ALLOWED_HOSTS}" == *"="* ]]; then
    echo "Invalid MCC_ALLOWED_HOSTS value (must not contain '@' or '=')." >&2
    exit 1
  fi
  ENV_VARS="${ENV_VARS}@MCC_ALLOWED_HOSTS=${MCC_ALLOWED_HOSTS}"
fi

echo "Deploying ${SERVICE_NAME} to Cloud Run (${PROJECT_ID} / ${REGION}) with IAM/IAP edge auth..."
echo "Runtime service account: ${SERVICE_ACCOUNT} (requires only roles/aiplatform.user)"
gcloud run deploy "${SERVICE_NAME}" \
  --project "${PROJECT_ID}" \
  --region "${REGION}" \
  --source . \
  --service-account "${SERVICE_ACCOUNT}" \
  --timeout 300 \
  --cpu 1 \
  --memory 1Gi \
  --concurrency "${CONCURRENCY}" \
  --max-instances "${MAX_INSTANCES}" \
  --set-env-vars "^@^${ENV_VARS}" \
  --no-allow-unauthenticated
