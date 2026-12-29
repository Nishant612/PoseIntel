import {
  ApiProperty as Field,
  ApiPropertyOptional as Optional,
} from "@nestjs/swagger";
import { CameraKind } from "@prisma/client";
import { Transform, Type } from "class-transformer";
import {
  IsEmail,
  IsEnum,
  IsInt,
  IsString,
  IsUUID,
  Length,
  Matches,
  Max,
  MaxLength,
  Min,
  ValidateIf,
} from "class-validator";

const Trim = () =>
  Transform(({ value }) => (typeof value === "string" ? value.trim() : value));
const Provided = () => ValidateIf((_, value) => value !== undefined);

export class Login {
  @Field()
  @Transform(({ value }) =>
    typeof value === "string" ? value.trim().toLowerCase() : value,
  )
  @IsEmail()
  @MaxLength(254)
  email!: string;
  @Field({ minLength: 12, maxLength: 128, format: "password" })
  @IsString()
  @Length(12, 128)
  password!: string;
}
export class Join extends Login {
  @Field({ format: "password" })
  @IsString()
  @Length(16, 128)
  inviteCode!: string;
}
export class Register extends Login {
  @Field() @Trim() @IsString() @Length(1, 100) organization!: string;
}
export class Name {
  @Field() @Trim() @IsString() @Length(1, 100) name!: string;
}
export class CameraInput extends Name {
  @Field({ enum: CameraKind }) @IsEnum(CameraKind) kind!: CameraKind;
  @Field({ description: "Local source alias only. No URL, password or path." })
  @Matches(/^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}$/)
  source!: string;
}
export class Page {
  @Optional({ default: 1 })
  @Provided()
  @Type(() => Number)
  @IsInt()
  @Min(1)
  @Max(10000)
  page = 1;
  @Optional({ default: 20 })
  @Provided()
  @Type(() => Number)
  @IsInt()
  @Min(1)
  @Max(100)
  limit = 20;
}
export class CameraQuery extends Page {
  @Optional({ enum: CameraKind })
  @Provided()
  @IsEnum(CameraKind)
  kind?: CameraKind;
  @Optional() @Provided() @Trim() @IsString() @Length(1, 100) q?: string;
}
export class SessionInput {
  @Field() @IsUUID() cameraId!: string;
  @Field() @IsUUID() workerId!: string;
}
export class WorkerInput extends Name {
  @Field() @IsInt() @Min(1) @Max(1024) capacity!: number;
}
export class EventInput {
  @Field() @IsUUID() sessionId!: string;
  @Field() @IsInt() @Min(0) @Max(2147483647) trackId!: number;
  @Field() @Matches(/^[a-z][a-z_]{0,49}$/) label!: string;
  @Field() @Min(0) @Max(1) confidence!: number;
}
export class AlertInput {
  @Field() @IsUUID() eventId!: string;
  @Field() @Trim() @IsString() @Length(1, 500) message!: string;
}
