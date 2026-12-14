"""Modelos Pydantic de la API: todo lo que entra y todo lo que sale se valida con estos esquemas."""

from typing import Literal

from pydantic import BaseModel, Field

Estado = Literal["PENDING", "RUNNING", "WAITING_APPROVAL", "DONE", "FAILED"]
ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"


class TareaRequest(BaseModel):
    pedido: str = Field(min_length=5, max_length=2000, description="Lo que tiene que resolver el sistema.")
    conversation_id: str | None = Field(
        default=None, pattern=ID_PATTERN,
        description="Para seguir una conversación anterior. Si no viene, se crea una nueva.",
    )
    enviar_a: str | None = Field(
        default=None, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
        description="Si se completa, el informe se manda a este mail: es una acción crítica y pide aprobación humana.",
    )


class TareaCreada(BaseModel):
    job_id: str
    conversation_id: str
    status: Estado
    estado_url: str


class AporteResumen(BaseModel):
    agente: str
    herramientas: list[str]


class AprobacionPendiente(BaseModel):
    accion: str
    destinatario: str
    motivo: str
    borrador: str


class Envio(BaseModel):
    estado: Literal["enviado", "rechazado"]
    destinatario: str
    comentario: str = ""


class EstadoTarea(BaseModel):
    job_id: str
    conversation_id: str
    status: Estado
    pedido: str
    enviar_a: str | None = None
    creado: str
    actualizado: str
    resultado: str | None = None
    aportes: list[AporteResumen] | None = None
    envio: Envio | None = None
    aprobacion_pendiente: AprobacionPendiente | None = None
    error: str | None = None


class DecisionHumana(BaseModel):
    aprobado: bool
    comentario: str = Field(default="", max_length=500)


class AprobacionAceptada(BaseModel):
    job_id: str
    status: Estado
    decision: DecisionHumana


class Turno(BaseModel):
    pedido: str
    respuesta: str | None = Field(default=None, description="Vacía si el turno no terminó (falló o espera aprobación)")
    envio: str | None = None


class Conversacion(BaseModel):
    conversation_id: str
    turnos: list[Turno]
    esperando_aprobacion: bool


class Salud(BaseModel):
    status: Literal["ok"]
    redis: Literal["ok"]
    vectores_en_indice: int
