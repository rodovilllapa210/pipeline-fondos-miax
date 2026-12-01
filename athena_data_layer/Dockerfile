# Construir desde la raíz; misma versión que el entorno de pruebas local.
FROM public.ecr.aws/lambda/python:3.13

COPY athena_data_layer/requirements.txt ${LAMBDA_TASK_ROOT}/
RUN pip install --no-cache-dir --only-binary=:all: -r ${LAMBDA_TASK_ROOT}/requirements.txt --target "${LAMBDA_TASK_ROOT}"

COPY athena_data_layer/app.py athena_data_layer/procesar_s3.py athena_data_layer/transformar.py athena_data_layer/catalogo.py ${LAMBDA_TASK_ROOT}/
CMD ["app.handler"]
