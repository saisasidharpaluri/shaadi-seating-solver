FROM public.ecr.aws/lambda/python:3.12
COPY backend/requirements.txt ${LAMBDA_TASK_ROOT}/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY solver.py ${LAMBDA_TASK_ROOT}/solver.py
COPY backend/solver_handler.py ${LAMBDA_TASK_ROOT}/solver_handler.py
CMD ["solver_handler.handler"]
