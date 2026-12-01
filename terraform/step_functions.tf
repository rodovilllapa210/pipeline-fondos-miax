# Máquina de estados que encadena las cuatro etapas. Cada etapa recibe como entrada el resumen
# de la anterior (bucket, prefijo, fecha, claves...).
#
#   Descarga ──> Markdown (Map: un PDF por invocación) ──> Extraccion ──> Publicacion
#
# La etapa 2 se reparte en una invocación por PDF para no chocar con el límite de 15 minutos
# de Lambda (el OCR tarda varios segundos por página); después se juntan las claves de todos
# los Markdown en un único evento para la etapa 3.

locals {
  # Reintentos ante errores transitorios del servicio Lambda (no ante ErrorEtapa ni fallos del código)
  reintentos_lambda = [{
    ErrorEquals     = ["Lambda.ServiceException", "Lambda.AWSLambdaException", "Lambda.SdkClientException", "Lambda.TooManyRequestsException"]
    IntervalSeconds = 5
    MaxAttempts     = 3
    BackoffRate     = 2
  }]


  definicion_pipeline = {
    Comment       = "Pipeline de fondos con reutilizacion y control de errores"
    QueryLanguage = "JSONata"
    StartAt       = "SeleccionarModo"

    States = {

      SeleccionarModo = {
        Type = "Choice"
        Choices = [
          {
            Condition = "{% $not($exists($states.input.modo)) or $states.input.modo = 'completo' %}"
            Next      = "Descarga"
          },
          {
            Condition = "{% $states.input.modo = 'desde_pdf' %}"
            Next      = "ValidarEntradaPDF"
          },
          {
            Condition = "{% $states.input.modo = 'desde_markdown' %}"
            Next      = "ValidarEntradaMarkdown"
          }
        ]
        Default = "ErrorEntrada"
      }

      Descarga = {
        Type     = "Task"
        Resource = "arn:aws:states:::lambda:invoke"
        Arguments = {
          FunctionName = aws_lambda_function.etapa["webscrapper"].arn
          Payload      = "{% $states.input %}"
        }
        Output = "{% $states.result.Payload %}"
        Retry  = local.reintentos_lambda
        Next   = "ValidarDescarga"
      }

      ValidarDescarga = {
        Type = "Choice"
        Choices = [
          {
            Condition = "{% $count($states.input.fallos) > 0 %}"
            Next      = "ErrorDescarga"
          }
        ]
        Default = "SeleccionarKID"
      }

      SeleccionarKID = {
        Type   = "Pass"
        Output = "{% $merge([$states.input, {'claves': $filter($states.input.claves, function($v){$substring($v, -$length('_datos_fundamentales.pdf')) = '_datos_fundamentales.pdf'})}]) %}"
        Next   = "ValidarEntradaPDF"
      }

      ValidarEntradaPDF = {
        Type = "Choice"
        Choices = [
          {
            Condition = "{% $type($states.input.claves) = 'array' and $count($states.input.claves) > 0 and $type($states.input.bucket) = 'string' and $type($states.input.prefijo) = 'string' and $type($states.input.fecha) = 'string' %}"
            Next      = "Markdown"
          }
        ]
        Default = "ErrorEntrada"
      }

      Markdown = {
        Type           = "Map"
        Items          = "{% $states.input.claves %}"
        MaxConcurrency = var.pdfs_en_paralelo

        ItemSelector = {
          bucket       = "{% $states.input.bucket %}"
          prefijo      = "{% $states.input.prefijo %}"
          fecha        = "{% $states.input.fecha %}"
          claves       = "{% [$states.context.Map.Item.Value] %}"
          sobrescribir = false
        }

        ItemProcessor = {
          ProcessorConfig = { Mode = "INLINE" }
          StartAt         = "ConvertirPdf"

          States = {
            ConvertirPdf = {
              Type     = "Task"
              Resource = "arn:aws:states:::lambda:invoke"

              Arguments = {
                FunctionName = aws_lambda_function.etapa["pdf_markdown"].arn
                Payload      = "{% $states.input %}"
              }

              Output = "{% $states.result.Payload %}"
              Retry  = local.reintentos_lambda
              End    = true
            }
          }
        }

        Output = "{% {'bucket': $states.input.bucket, 'prefijo': $states.input.prefijo, 'fecha': $states.input.fecha, 'claves': $reduce($states.result, function($a,$v){$append($a,$v.claves)}, []), 'fallos': $reduce($states.result, function($a,$v){$append($a,$v.fallos)}, [])} %}"

        Next = "ValidarConversion"
      }

      ValidarConversion = {
        Type = "Choice"
        Choices = [
          {
            Condition = "{% $count($states.input.fallos) > 0 %}"
            Next      = "ErrorConversion"
          }
        ]
        Default = "ValidarEntradaMarkdown"
      }

      ValidarEntradaMarkdown = {
        Type = "Choice"
        Choices = [
          {
            Condition = "{% $type($states.input.claves) = 'array' and $count($states.input.claves) > 0 and $type($states.input.bucket) = 'string' and $type($states.input.prefijo) = 'string' and $type($states.input.fecha) = 'string' %}"
            Next      = "Extraccion"
          }
        ]
        Default = "ErrorEntrada"
      }

      Extraccion = {
        Type     = "Task"
        Resource = "arn:aws:states:::lambda:invoke"

        Arguments = {
          FunctionName = aws_lambda_function.etapa["structured_output"].arn
          Payload      = "{% $merge([$states.input, {'sobrescribir': false}]) %}"
        }

        Output = "{% $states.result.Payload %}"
        Retry  = local.reintentos_lambda
        Next   = "ValidarExtraccion"
      }

      ValidarExtraccion = {
        Type = "Choice"
        Choices = [
          {
            Condition = "{% $count($states.input.fallos) > 0 or $count($states.input.claves) = 0 %}"
            Next      = "ErrorExtraccion"
          }
        ]
        Default = "Publicacion"
      }

      Publicacion = {
        Type     = "Task"
        Resource = "arn:aws:states:::lambda:invoke"
        Arguments = {
          FunctionName = aws_lambda_function.etapa["athena_data_layer"].arn
          Payload      = "{% $states.input %}"
        }
        # La Lambda conserva el resumen de extracción en raíz y añade publicacion.
        Output = "{% $states.result.Payload %}"
        Retry  = local.reintentos_lambda
        Next   = "ValidarPublicacion"
      }

      ValidarPublicacion = {
        Type = "Choice"
        Choices = [
          {
            Condition = "{% $count($states.input.publicacion.fallos) = 0 and (($states.input.publicacion.publicado = true and $states.input.publicacion.registros > 0) or $states.input.publicacion.estado = 'omitida_captura_incompleta') %}"
            Next      = "PipelineCorrecto"
          }
        ]
        Default = "ErrorPublicacion"
      }

      PipelineCorrecto = {
        Type = "Succeed"
      }

      ErrorEntrada = {
        Type  = "Fail"
        Error = "EntradaInvalida"
        Cause = "Modo incorrecto o ausencia de bucket, prefijo, fecha o claves."
      }

      ErrorDescarga = {
        Type  = "Fail"
        Error = "DescargaIncompleta"
        Cause = "Se han registrado fallos durante la descarga documental."
      }

      ErrorConversion = {
        Type  = "Fail"
        Error = "ConversionIncompleta"
        Cause = "Se han registrado fallos durante la conversion a Markdown."
      }

      ErrorExtraccion = {
        Type  = "Fail"
        Error = "ExtraccionIncompleta"
        Cause = "Se han registrado fallos durante la extraccion de los KID."
      }

      ErrorPublicacion = {
        Type  = "Fail"
        Error = "PublicacionIncompleta"
        Cause = "La cuarta etapa no devolvio una publicacion valida ni una omision explicita."
      }
    }
  }
}

resource "aws_sfn_state_machine" "pipeline" {
  name       = "pipeline-fondos"
  role_arn   = aws_iam_role.step_functions.arn
  definition = jsonencode(local.definicion_pipeline)
}

data "aws_iam_policy_document" "asumir_step_functions" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["states.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "step_functions" {
  name               = "pipeline-fondos-step-functions"
  assume_role_policy = data.aws_iam_policy_document.asumir_step_functions.json
}

data "aws_iam_policy_document" "step_functions" {
  statement {
    sid     = "InvocarEtapas"
    actions = ["lambda:InvokeFunction"]
    resources = flatten([
      for etapa in values(local.etapas) : [
        "arn:aws:lambda:${var.region}:${local.cuenta}:function:${etapa.funcion}",
        "arn:aws:lambda:${var.region}:${local.cuenta}:function:${etapa.funcion}:*"
      ]
    ])
  }
}

resource "aws_iam_role_policy" "step_functions" {
  name   = "invocar-etapas"
  role   = aws_iam_role.step_functions.id
  policy = data.aws_iam_policy_document.step_functions.json
}
