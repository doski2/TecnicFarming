--
-- SHTelemetry - Extensiones para capturar datos adicionales
-- Soporte para MoreRealistic_FS25 y otros mods
-- 
-- Este archivo contiene funciones para capturar datos extendidos
-- del vehículo cuando estén disponibles en mods instalados.
--

-- ============================================================================
-- CAPTURA EXTENDIDA DE POSICIÓN Y ROTACIÓN
-- ============================================================================

function SHTelemetry:captureVehiclePositionAndRotation(vehicle, telemetry)
	if vehicle == nil or vehicle.rootNode == nil then return end
	
	-- Posición global del vehículo
	local x, y, z = getWorldTranslation(vehicle.rootNode)
	telemetry.vehiclePositionX = x
	telemetry.vehiclePositionY = y
	telemetry.vehiclePositionZ = z
	
	-- Rotación bruta del vehículo (reservada para referencia, NO usar para pitch/roll)
	local rx, ry, rz = getWorldRotation(vehicle.rootNode)
	telemetry.vehicleRotationX = rx
	telemetry.vehicleRotationY = ry
	telemetry.vehicleRotationZ = rz

	-- Pitch y Roll CORRECTOS: extraídos de los ejes locales del vehículo proyectados
	-- al espacio mundial. Este método es inmune al giro (yaw) del vehículo.
	--
	-- PITCH: proyectar el eje "adelante" local (0,0,1) al mundo.
	--   La componente Y del vector resultante = seno(pitch).
	--   Positivo = subiendo cuesta adelante. Negativo = bajando.
	local fdx, fdy, fdz = localDirectionToWorld(vehicle.rootNode, 0, 0, 1)
	local pitchRad = math.asin(math.max(-1.0, math.min(1.0, fdy)))
	telemetry.pitch = math.deg(pitchRad)

	-- ROLL: proyectar el eje "derecha" local (1,0,0) al mundo.
	--   La componente Y del vector resultante = seno(roll).
	--   Positivo = lado derecho más alto. Negativo = lado izquierdo más alto.
	local rdx, rdy, rdz = localDirectionToWorld(vehicle.rootNode, 1, 0, 0)
	local rollRad = math.asin(math.max(-1.0, math.min(1.0, rdy)))
	telemetry.roll = math.deg(rollRad)
	
	-- Velocidad en km/h (getLastSpeed() ya retorna km/h en FS25)
	telemetry.speedKmh = math.max(0, vehicle:getLastSpeed())
end

-- ============================================================================
-- CAPTURA DE CARGA DE TRABAJO (IMPLEMENT USAGE)
-- ============================================================================

-- Detecta el tipo de trabajo según las especializaciones del implemento.
-- Nombres verificados contra el SDK de FS25 (dataS/scripts/vehicles/specializations):
-- discos y subsoladores usan spec_cultivator; esparcidores y abonadoras usan spec_sprayer.
local function detectWorkType(obj)
	-- COSECHADORAS
	if obj.spec_combine           ~= nil then return "HARVESTER"  end
	if obj.spec_cutter            ~= nil then return "HARVESTER"  end
	-- SEMBRADORAS (FertilizingSowingMachine también registra spec_sowingMachine)
	if obj.spec_sowingMachine            ~= nil then return "SOWER" end
	if obj.spec_fertilizingSowingMachine ~= nil then return "SOWER" end
	-- PULVERIZADORAS / ABONADORAS / ESPARCIDORES
	if obj.spec_sprayer           ~= nil then return "SPRAYER"    end
	-- ARADOS
	if obj.spec_plow              ~= nil then return "PLOW"       end
	-- CULTIVADORES y preparación del suelo
	if obj.spec_cultivator            ~= nil then return "CULTIVATOR" end
	if obj.spec_fertilizingCultivator ~= nil then return "CULTIVATOR" end
	if obj.spec_mulcher               ~= nil then return "CULTIVATOR" end
	if obj.spec_weeder                ~= nil then return "CULTIVATOR" end
	if obj.spec_roller                ~= nil then return "CULTIVATOR" end
	if obj.spec_plowPacker            ~= nil then return "CULTIVATOR" end
	if obj.spec_ridgeFormer           ~= nil then return "CULTIVATOR" end
	if obj.spec_stonePicker           ~= nil then return "CULTIVATOR" end
	-- SEGADORAS / EMPACADORAS
	if obj.spec_mower             ~= nil then return "MOWER"      end
	if obj.spec_tedder            ~= nil then return "MOWER"      end
	if obj.spec_windrower         ~= nil then return "MOWER"      end
	if obj.spec_baler             ~= nil then return "BALER"      end
	-- FALLBACK: cualquier implemento con área de trabajo = trabajo de campo genérico
	if obj.spec_workArea          ~= nil then return "FIELDWORK"  end
	-- TRANSPORTE (remolques sin área de trabajo): no se graba
	if obj.spec_trailer           ~= nil then return "TRANSPORT"  end
	return "UNKNOWN"
end

function SHTelemetry:captureWorkData(vehicle, telemetry)
	if vehicle == nil then return end

	-- Valores por defecto del implemento
	telemetry.implementName    = ""
	telemetry.implementLowered = false
	telemetry.implementWorking = false
	telemetry.workType         = "UNKNOWN"

	-- Prioridad de tipo de trabajo: el implemento con mayor prioridad se usa
	-- para grabar aunque haya varios enganchados (p.ej. contrapeso frontal + sembradora).
	local typePriority = {
		HARVESTER = 10, SOWER = 9, CULTIVATOR = 8, PLOW = 7,
		MOWER = 6, BALER = 6, SPRAYER = 5, FIELDWORK = 3, TRANSPORT = 2
	}  -- UNKNOWN = 0 (no en tabla)

	-- Función local: capturar datos de un objeto-implemento concreto hacia telemetry
	local function captureImplData(impl)
		-- Nombre del implemento
		local fullName = ""
		if impl.getFullName ~= nil then fullName = impl:getFullName() or "" end
		if fullName == "" and impl.getName ~= nil then fullName = impl:getName() or "" end
		telemetry.implementName = fullName

		-- Tipo de trabajo
		telemetry.workType = detectWorkType(impl)

		-- Lowered: usar getIsLowered() del SDK (vía jointDesc.moveDown del attacher joint)
		-- El argumento es el valor devuelto por los enganches que no suben ni bajan
		-- (remolques, contrapesos): false, para que no cuenten como "bajados".
		if impl.getIsLowered ~= nil then
			telemetry.implementLowered = impl:getIsLowered(false)
		else
			telemetry.implementLowered = false
		end

		-- Fallback si getIsLowered() retorna false: usar spec_foldable.foldAnimTime.
		-- SDK Foldable.lua: foldAnimTime ∈ [0,1]; posición trabajo = extremo completado.
		-- En posición transporte la animación está en curso o en zona media (0.1–0.9).
		-- Se aplica a cualquier implemento de campo (no TRANSPORT/UNKNOWN).
		if not telemetry.implementLowered then
			local wt = telemetry.workType
			if wt ~= "TRANSPORT" and wt ~= "UNKNOWN" then
				local sf = impl.spec_foldable
				if sf ~= nil then
					-- Trabajo = animación completa en cualquiera de los dos extremos
					local anim = sf.foldAnimTime
					if anim == nil or anim < 0.1 or anim > 0.9 then
						telemetry.implementLowered = true
					end
				else
					-- Sin spec_foldable → bajado si el vehículo se mueve
					telemetry.implementLowered = (telemetry.speedKmh ~= nil and telemetry.speedKmh > 0.3)
				end
			end
		end

		-- Working: specs que exponen isWorking directamente en el implemento
		local working = false
		local specNames = {"spec_cultivator", "spec_plow", "spec_mower",
		                   "spec_cutter", "spec_sowingMachine",
		                   "spec_fertilizingSowingMachine", "spec_sprayer"}
		for _, sn in ipairs(specNames) do
			local sp = impl[sn]
			if sp ~= nil and sp.isWorking ~= nil then
				working = sp.isWorking
				break
			end
		end

		-- Áreas de trabajo activas según el SDK (WorkArea:getIsWorkAreaActive)
		if not working then
			local specWork = impl.spec_workArea
			if specWork ~= nil and specWork.workAreas ~= nil and impl.getIsWorkAreaActive ~= nil then
				for _, wa in ipairs(specWork.workAreas) do
					if impl:getIsWorkAreaActive(wa) then working = true; break end
				end
			end
		end

		-- Fallback final: bajado + vehículo moviéndose
		if not working then
			working = telemetry.implementLowered and
			          (telemetry.speedKmh ~= nil and telemetry.speedKmh > 0.3)
		end

		telemetry.implementWorking = working
	end

	-- Buscar implementos acoplados y elegir el de mayor prioridad
	-- SDK AttacherJoints.lua: spec.attachedImplements = {} (línea 458); implement.object ~= nil si hay acoplado
	if vehicle.spec_attacherJoints ~= nil then
		local attachedImplements = vehicle.spec_attacherJoints.attachedImplements
		telemetry.implementsAttached = 0

		if attachedImplements ~= nil then
			local bestImpl = nil
			local bestPrio = -1

			for _, implement in ipairs(attachedImplements) do
				if implement.object ~= nil then
					telemetry.implementsAttached = telemetry.implementsAttached + 1
					local wt   = detectWorkType(implement.object)
					local prio = typePriority[wt] or 0
					if prio > bestPrio then
						bestPrio = prio
						bestImpl = implement.object
					end
				end
			end

			-- Capturar datos del implemento de mayor prioridad (o único disponible)
			if bestImpl ~= nil then
				captureImplData(bestImpl)
			end
		end
	end

	-- Para cosechadoras: fallback via spec_combine.attachedCutters
	-- (por si el cabezal no apareció en attachedImplements)
	-- spec_combine.attachedCutters = { [cutterObj] = cutterObj, ... } — tabla hash, NO array
	if telemetry.implementsAttached == 0 and vehicle.spec_combine ~= nil then
		local specCombine = vehicle.spec_combine
		if specCombine.attachedCutters ~= nil and specCombine.numAttachedCutters ~= nil
			and specCombine.numAttachedCutters > 0 then
			telemetry.implementsAttached = specCombine.numAttachedCutters
			telemetry.workType = "HARVESTER"
			local _, cutter = next(specCombine.attachedCutters)
			if cutter ~= nil then
				local fullName = ""
				if cutter.getFullName ~= nil then fullName = cutter:getFullName() or "" end
				if fullName == "" and cutter.getName ~= nil then fullName = cutter:getName() or "" end
				telemetry.implementName = fullName
				-- Lowered via SDK
				if cutter.getIsLowered ~= nil then
					telemetry.implementLowered = cutter:getIsLowered(true)
				else
					telemetry.implementLowered = true
				end
				-- Working: spec_cutter.isWorking o fallback de velocidad
				local working = false
				if cutter.spec_cutter ~= nil and cutter.spec_cutter.isWorking ~= nil then
					working = cutter.spec_cutter.isWorking
				end
				if not working then
					working = telemetry.implementLowered and
					          (telemetry.speedKmh ~= nil and telemetry.speedKmh > 0.3)
				end
				telemetry.implementWorking = working
			end
		end
	end

	-- Trillando (solo cosechadoras): la cosechadora está encendida (TurnOnVehicle), es decir, cabezal y
	-- trilla en marcha. Con el cabezal bajado pero sin trillar (giros, pasar por lo ya cosechado) el consumo
	-- es mucho menor, así que no es "trabajo". nil = no es cosechadora o el SDK no lo expone.
	telemetry.isThreshing = nil
	if vehicle.spec_combine ~= nil and vehicle.getIsTurnedOn ~= nil then
		telemetry.isThreshing = vehicle:getIsTurnedOn() == true
	end

	-- Detectar tipo de cultivo activo (solo cosechadoras).
	-- spec_combine.lastValidInputFruitType persiste aunque el tanque esté vacío.
	-- FruitType.UNKNOWN = 0; índices > 0 son cultivos válidos.
	telemetry.cropType = ""
	if vehicle.spec_combine ~= nil then
		local fruitTypeIdx = vehicle.spec_combine.lastValidInputFruitType
		if fruitTypeIdx ~= nil and fruitTypeIdx > 0 then
			local fruitDesc = g_fruitTypeManager:getFruitTypeByIndex(fruitTypeIdx)
			if fruitDesc ~= nil and fruitDesc.name ~= nil then
				telemetry.cropType = fruitDesc.name  -- ej: "WHEAT", "MAIZE", "SUNFLOWER"
			end
		end
	end
end

-- ============================================================================
-- CAPTURA DE DATOS DE RUEDAS Y SUSPENSIÓN
-- ============================================================================

function SHTelemetry:captureWheelData(vehicle, telemetry)
	if vehicle == nil or vehicle.spec_wheels == nil then return end

	local spec_wheels    = vehicle.spec_wheels
	local spec_motorized = vehicle.spec_motorized
	telemetry.wheelCount = 0

	-- Patinaje medio de las ruedas motrices calculado por MoreRealistic (0-1)
	if spec_wheels.mrAvgDrivenWheelsSlip ~= nil then
		telemetry.mrAvgDrivenWheelsSlip = math.abs(spec_wheels.mrAvgDrivenWheelsSlip)
	end

	-- Inicializar array de tracción (4 ruedas: FL, FR, RL, RR)
	telemetry.wheelTraction = {
		{ position = "FL", motorized = false, torquePercent = 0, slip = 0, speedMs = 0, contact = false },
		{ position = "FR", motorized = false, torquePercent = 0, slip = 0, speedMs = 0, contact = false },
		{ position = "RL", motorized = false, torquePercent = 0, slip = 0, speedMs = 0, contact = false },
		{ position = "RR", motorized = false, torquePercent = 0, slip = 0, speedMs = 0, contact = false }
	}

	-- ================================================================
	-- PASO 1: Detectar ruedas motorizadas desde los diferenciales
	-- FS25 SDK usa diffIndex1/diffIndex2 + diffIndex1IsWheel/diffIndex2IsWheel
	-- para identificar si el extremo del diferencial es una rueda (true)
	-- o un sub-diferencial (false)
	-- ================================================================
	local motorizedWheelIndices = {}

	if spec_motorized ~= nil and spec_motorized.differentials ~= nil then
		for _, diff in ipairs(spec_motorized.differentials) do
			-- Formato oficial FS25: diffIndex1 + diffIndex1IsWheel
			if diff.diffIndex1IsWheel and diff.diffIndex1 ~= nil then
				motorizedWheelIndices[diff.diffIndex1] = true
			end
			if diff.diffIndex2IsWheel and diff.diffIndex2 ~= nil then
				motorizedWheelIndices[diff.diffIndex2] = true
			end
			-- Fallback: formatos alternativos encontrados en mods
			if diff.wheelIndex ~= nil then
				motorizedWheelIndices[diff.wheelIndex] = true
			end
			if diff.leftWheelIndex ~= nil then
				motorizedWheelIndices[diff.leftWheelIndex] = true
			end
			if diff.rightWheelIndex ~= nil then
				motorizedWheelIndices[diff.rightWheelIndex] = true
			end
		end
	end

	-- Fallback por driveMode por rueda (algunos builds de FS25)
	if spec_wheels.wheels ~= nil then
		for i, wheel in ipairs(spec_wheels.wheels) do
			if wheel.driveMode ~= nil and wheel.driveMode ~= 0 then
				motorizedWheelIndices[i] = true
			end
		end
	end

	-- Fallback final: si hay motor pero no se detectó ningún índice,
	-- marcar las 4 primeras ruedas (tractor estándar 4WD)
	if spec_motorized ~= nil and next(motorizedWheelIndices) == nil then
		for i = 1, math.min(4, spec_wheels.wheels and #spec_wheels.wheels or 4) do
			motorizedWheelIndices[i] = true
		end
	end

	-- ================================================================
	-- PASO 2: Torque del motor como señal global de respaldo
	-- motorLoad (confirmado funcional: activa el flash rojo) = carga aplicada en %.
	-- Se refina con torqueNm/maxTorqueNm si ambos están disponibles.
	-- ================================================================
	local motor          = spec_motorized ~= nil and spec_motorized.motor or nil
	local motorTorquePct = math.max(0, math.min(100, telemetry.motorLoad or 0))

	local tNm  = telemetry.torqueNm  or 0
	local tMax = telemetry.maxTorqueNm or 0
	-- peakTorq en kN·m: usado como referencia en PASO 3 si wheel.physics.torque existe
	local peakTorq = (motor and motor.peakMotorTorque) or (tMax > 0 and tMax / 1000 or 1.0)
	if peakTorq <= 0 then peakTorq = 1.0 end
	if tMax > 0 and tNm > 0 then
		-- Ratio más preciso cuando el main Lua capturó ambos valores
		motorTorquePct = math.max(0, math.min(100, math.abs(tNm) / tMax * 100))
	end

	-- ================================================================
	-- PASO 3: Recorrer ruedas y capturar todos los datos disponibles
	-- ================================================================
	if spec_wheels.wheels ~= nil then
		for i, wheel in ipairs(spec_wheels.wheels) do
			telemetry.wheelCount = telemetry.wheelCount + 1

			if i <= 4 then
				local wt  = telemetry.wheelTraction[i]
				local ph  = wheel.physics

				-- ── Detección de rueda motorizada ─────────────────────────
				-- Prioridad: mrIsDriven de MR (más fiable) > índices de diferencial
				local isMotorized
				if ph ~= nil and ph.mrIsDriven ~= nil then
					isMotorized = ph.mrIsDriven
				else
					isMotorized = motorizedWheelIndices[i] or false
				end
				wt.motorized = isMotorized

				-- ── Slip por rueda ────────────────────────────────────────
				wt.slip = 0

				-- ── Velocidad de rueda [m/s] ───────────────────────────────
				-- MR: mrLastWheelSpeed. SDK: netInfo.xDriveSpeed (rad/s) * radio.
				-- (physics.rotSpeed es un parámetro de dirección, no la velocidad de giro.)
				local spd = 0
				if ph ~= nil then
					if ph.mrLastWheelSpeed ~= nil then
						spd = ph.mrLastWheelSpeed
					elseif ph.netInfo ~= nil and ph.netInfo.xDriveSpeed ~= nil and ph.radius ~= nil then
						spd = ph.netInfo.xDriveSpeed * ph.radius
					end
				end
				wt.speedMs = math.abs(spd)

				-- ── Contacto con el suelo ──────────────────────────────────
				if ph ~= nil then
					wt.contact = (ph.hasGroundContact == true)
				end

				-- ── Torque por rueda ───────────────────────────────────────
				-- ph.torque existe en FS25 pero siempre es 0.0 (non-nil): no usarlo.
				-- MR tampoco expone torque individual. Usar la carga global del motor.
				if isMotorized then
					wt.torquePercent = motorTorquePct
				end

				-- ================================================================
				-- CAMPOS EXCLUSIVOS DE MOREALISTIC_FS25
				-- ================================================================
				if ph ~= nil then

					-- Carga de neumático en KN (peso distribuido sobre esta rueda)
					-- mrLastTireLoadS = versión suavizada (0.99/0.01) → distribución TRQ más estable
					if ph.mrLastTireLoadS ~= nil then
						wt.tireLoadKN = ph.mrLastTireLoadS
					elseif ph.mrLastTireLoad ~= nil then
						wt.tireLoadKN = ph.mrLastTireLoad
					end

					-- Slip longitudinal MR (más preciso que netInfo.slip)
					-- Positivo = tracción hacia adelante, negativo = bloqueo de freno
					if ph.mrLastLongSlip ~= nil then
						wt.longSlip = math.abs(ph.mrLastLongSlip)
						wt.longSlipSigned = ph.mrLastLongSlip -- con signo: + tracción, − bloqueo de freno
					end

					-- Slip lateral MR (derrape en curva)
					-- 0 = recto, valores altos = derrapando en curva
					if ph.mrLastLatSlip ~= nil then
						wt.latSlip = math.abs(ph.mrLastLatSlip)
					end

					-- Tipo de suelo bajo esta rueda (MR)
					-- Usar las constantes WheelsUtil.GROUND_* directamente, igual que MR,
					-- en lugar de números hardcodeados cuyos valores son opacos.
					if ph.mrLastGroundType ~= nil then
						local gt = ph.mrLastGroundType
						if     gt == WheelsUtil.GROUND_FIELD        then wt.groundType = "FIELD"
						elseif gt == WheelsUtil.GROUND_SOFT_TERRAIN then wt.groundType = "SOFT"
						elseif gt == WheelsUtil.GROUND_HARD_TERRAIN then wt.groundType = "HARD"
						elseif gt == WheelsUtil.GROUND_ROAD         then wt.groundType = "ROAD"
						end
					end

					-- Resistencia a la rodadura MR (factor compuesto: presión + humedad + tipo suelo)
					-- 1.0 = sin resistencia (asfalto seco), >1 = mayor resistencia (campo húmedo)
					if ph.mrLastRrFx ~= nil then
						wt.rrFx = ph.mrLastRrFx
					end

					-- Factor de presión del neumático MR (NUEVO en MR 0.26.03.25)
					-- Refleja cuánto se "hunde" el neumático por la carga (presión suelo/neumático)
					-- Valores altos = más hundimiento = más resistencia a la rodadura en campo
					if ph.mrLastPressureFx ~= nil then
						wt.pressureFx = ph.mrLastPressureFx
					end

					-- MR driven detection: ya aplicado antes del cálculo de torque

					-- Fallback vanilla FS25: si MR no asignó ground type,
					-- estimar usando densityType (campo ≠ 0) y groundDepth
					if wt.groundType == nil then
						-- densityType ~= 0 = rueda sobre terreno de campo (cultivado, sembrado, etc.)
						if ph.densityType ~= nil and ph.densityType ~= 0 then
							wt.groundType = "FIELD"
						elseif ph.groundDepth ~= nil then
							if     ph.groundDepth >= 0.8 then wt.groundType = "SOFT"
							elseif ph.groundDepth >= 0.1 then wt.groundType = "HARD"
							else                              wt.groundType = "ROAD"
							end
						end
					end
				end
			end
		end
	end

	-- ================================================================
	-- PASO 4: Determinar driveType
	-- Si MR está activo y mrIsDriven está disponible, usarlo directamente
	-- (resultado más fidedigno que la detección por índices de diferencial)
	-- ================================================================
	local useMrDriven = false
	if vehicle.mrIsMrVehicle and spec_wheels.wheels ~= nil then
		local frontDriven = false
		local rearDriven  = false
		for i, wheel in ipairs(spec_wheels.wheels) do
			if wheel.physics ~= nil and wheel.physics.mrIsDriven ~= nil then
				useMrDriven = true
				if i <= 2 and wheel.physics.mrIsDriven then frontDriven = true end
				if i >= 3 and wheel.physics.mrIsDriven then rearDriven  = true end
			end
		end
		if useMrDriven then
			if frontDriven and rearDriven then
				telemetry.driveType = "4WD"
			elseif frontDriven then
				telemetry.driveType = "FWD"
			elseif rearDriven then
				telemetry.driveType = "RWD"
			else
				telemetry.driveType = "2WD"
			end
		end
	end

	if not useMrDriven then
		-- Fallback: índices de diferencial resueltos en PASO 1
		local frontMotorized = motorizedWheelIndices[1] or motorizedWheelIndices[2] or false
		local rearMotorized  = motorizedWheelIndices[3] or motorizedWheelIndices[4] or false

		if frontMotorized and rearMotorized then
			telemetry.driveType = "4WD"
		elseif frontMotorized then
			telemetry.driveType = "FWD"
		elseif rearMotorized then
			telemetry.driveType = "RWD"
		else
			telemetry.driveType = (spec_motorized ~= nil) and "4WD" or "2WD"
		end
	end

	-- ================================================================
	-- PASO 5: Redistribuir torque por rueda según peso real (mrLastTireLoad)
	-- motorTorquePct es global → cada rueda recibe proporcionalmente a su carga
	-- Ruedas traseras trasladadas de carga (campo con tiro) → más TRQ visualizado
	-- Solo aplica cuando MR reporta tireLoadKN para al menos 2 ruedas driven
	-- ================================================================
	if motorTorquePct > 0 then
		local totalDrivenLoad = 0
		local nDriven         = 0
		for i = 1, 4 do
			local wt = telemetry.wheelTraction[i]
			if wt.motorized then
				nDriven = nDriven + 1
				if wt.tireLoadKN ~= nil then
					totalDrivenLoad = totalDrivenLoad + wt.tireLoadKN
				end
			end
		end
		-- Solo redistribuir si tenemos carga real de MR; si no, dejar motorTorquePct igual para todas
		if totalDrivenLoad > 0 and nDriven > 0 then
			local avgLoad = totalDrivenLoad / nDriven
			for i = 1, 4 do
				local wt = telemetry.wheelTraction[i]
				if wt.motorized and wt.tireLoadKN ~= nil then
					-- ratio > 1 → rueda más cargada → más TRQ; ratio < 1 → menos TRQ
					local ratio = wt.tireLoadKN / avgLoad
					wt.torquePercent = math.max(0, math.min(100, motorTorquePct * ratio))
				end
			end
		end
	end
end



-- ============================================================================
-- FUNCIÓN PRINCIPAL: CAPTURAR TODAS LAS EXTENSIONES
-- ============================================================================

-- ============================================================================
-- CONTEXTO AUTOMÁTICO: campo, ancho de trabajo y precio del gasoil
-- ============================================================================
-- Evita que el usuario tenga que teclearlos. Todo va con pcall en el llamador; cada dato falla por separado.

-- L3: recorrer childVehicles, fillUnits y marcas de IA en cada tick (30 Hz) es caro y estos datos
-- cambian despacio (campo, ancho, carga, precio). Se calculan como mucho cada CONTEXT_REFRESH_MS
-- y se reutilizan entre medias; si cambia el vehículo se recalculan al momento.
local CONTEXT_REFRESH_MS = 500

function SHTelemetry:captureContextData(vehicle, telemetry)
	if vehicle == nil then return end

	local ctx = SHTelemetry.Context
	local cache = ctx.contextCache
	if cache == nil or cache.vehicle ~= vehicle or ctx.CumulatedDt - cache.time >= CONTEXT_REFRESH_MS then
		-- Los campos se calculan en una tabla aparte (la posición se copia para el cálculo del campo)
		local values = { vehiclePositionX = telemetry.vehiclePositionX, vehiclePositionZ = telemetry.vehiclePositionZ }
		local ok, err = pcall(SHTelemetry.computeContextData, SHTelemetry, vehicle, values)
		if not ok then
			SHTelemetry:logThrottled("context", "[SHTelemetry] Error en captureContextData: " .. tostring(err), 10000)
		end
		values.vehiclePositionX = nil
		values.vehiclePositionZ = nil
		cache = { vehicle = vehicle, time = ctx.CumulatedDt, values = values }
		ctx.contextCache = cache
	end
	for k, v in pairs(cache.values) do telemetry[k] = v end
end

function SHTelemetry:computeContextData(vehicle, telemetry)
	if vehicle == nil then return end

	-- Campo: posición → parcela → campo. Es lo que hace el mod oficial Precision Farming
	-- (AdditionalFieldBuyInfo.lua): farmland.field y field:getId(), el número que se ve en el juego.
	telemetry.farmlandId = 0
	telemetry.fieldId = 0
	telemetry.fieldAreaHa = 0
	if g_farmlandManager ~= nil and telemetry.vehiclePositionX ~= nil then
		local okF, farmland = pcall(function()
			return g_farmlandManager:getFarmlandAtWorldPosition(telemetry.vehiclePositionX, telemetry.vehiclePositionZ)
		end)
		if okF and farmland ~= nil then
			telemetry.farmlandId = farmland.id or 0
			if farmland.field ~= nil and farmland.field.getId ~= nil then
				local okId, fid = pcall(function() return farmland.field:getId() end)
				if okId and type(fid) == "number" then telemetry.fieldId = fid end
				-- Superficie del campo (Field.lua: self.areaHa = sqm / 10000): para saber si la semilla llega
				if type(farmland.field.areaHa) == "number" then telemetry.fieldAreaHa = farmland.field.areaHa end
			end
		end
	end

	-- Ancho de trabajo (m) = el mayor entre las marcas de IA y las áreas de trabajo de los implementos
	-- enganchados; misma lógica que AIAutomaticSteering:getAttacherToolWorkingWidth() del juego.
	local width = 0
	local root = vehicle.rootVehicle or vehicle
	for _, v in pairs(root.childVehicles or {}) do
		if v.getAIMarkers ~= nil then
			if v.updateAIMarkerWidth ~= nil then pcall(function() v:updateAIMarkerWidth() end) end
			local okM, _, _, _, _, markerWidth = pcall(function() return v:getAIMarkers() end)
			if okM and type(markerWidth) == "number" then width = math.max(width, markerWidth) end
		end
		if v.getAIWorkAreaWidth ~= nil then
			local okW, areaWidth = pcall(function() return v:getAIWorkAreaWidth() end)
			if okW and type(areaWidth) == "number" then width = math.max(width, areaWidth) end
		end
	end
	telemetry.workWidth = width

	-- Precio del gasoil por litro tal y como lo cobra el juego (dificultad económica incluida)
	telemetry.fuelPricePerLiter = 0
	if g_currentMission ~= nil and g_currentMission.economyManager ~= nil and FillType ~= nil then
		local okP, price = pcall(function() return g_currentMission.economyManager:getPricePerLiter(FillType.DIESEL) end)
		if okP and type(price) == "number" then telemetry.fuelPricePerLiter = price end
	end

	-- Ajuste de consumo de la partida (MR: 1 = la mitad, 2 = real, 3 = 2,5 veces)
	if g_currentMission ~= nil and g_currentMission.missionInfo ~= nil and g_currentMission.missionInfo.fuelUsage ~= nil then
		telemetry.fuelUsageSetting = g_currentMission.missionInfo.fuelUsage
	end

	-- Carga transportada: todo lo que hay en depósitos y cajas que no sea combustible (remolques, tolvas, cubas).
	-- Sirve para distinguir transporte vacío y cargado. Masa = litros × masa por litro (t/L), como en FillUnit.lua.
	-- El depósito de grano de la propia cosechadora (vehículo con spec_combine) NO cuenta como carga: va aparte
	-- en tank* (N19), para el modo cosechadora y para que una cosechadora llena no figure como "transporte cargado".
	local notCargo = {}
	if FillType ~= nil then
		for _, name in ipairs({"DIESEL", "DEF", "ELECTRICCHARGE", "METHANE", "AIR"}) do
			if FillType[name] ~= nil then notCargo[FillType[name]] = true end
		end
	end
	local cargoLiters, cargoCapacity, cargoMassT = 0, 0, 0
	local tankLiters, tankCapacity, tankMassT = 0, 0, 0
	for _, v in pairs(root.childVehicles or {}) do
		if v.getFillUnits ~= nil then
			local isTank = v.spec_combine ~= nil
			local okU, units = pcall(function() return v:getFillUnits() end)
			if okU and type(units) == "table" then
				for _, unit in ipairs(units) do
					-- ¿La unidad admite algo que no sea combustible?
					local isCargo = false
					if type(unit.supportedFillTypes) == "table" then
						for ftIndex in pairs(unit.supportedFillTypes) do
							if not notCargo[ftIndex] then isCargo = true break end
						end
					end
					local capacity = unit.capacity
					if isCargo and type(capacity) == "number" and capacity > 0 and capacity < 1e9 then
						if isTank then tankCapacity = tankCapacity + capacity else cargoCapacity = cargoCapacity + capacity end
						local ft = unit.fillType
						if type(unit.fillLevel) == "number" and ft ~= nil and not notCargo[ft] then
							if isTank then tankLiters = tankLiters + unit.fillLevel else cargoLiters = cargoLiters + unit.fillLevel end
							local okD, desc = pcall(function() return g_fillTypeManager:getFillTypeByIndex(ft) end)
							if okD and desc ~= nil and type(desc.massPerLiter) == "number" then
								if isTank then tankMassT = tankMassT + unit.fillLevel * desc.massPerLiter
								else cargoMassT = cargoMassT + unit.fillLevel * desc.massPerLiter end
							end
						end
					end
				end
			end
		end
	end
	telemetry.cargoLiters = cargoLiters
	telemetry.cargoCapacityL = cargoCapacity
	telemetry.cargoPct = cargoCapacity > 0 and math.min(100, cargoLiters / cargoCapacity * 100) or 0
	telemetry.cargoMassT = cargoMassT

	-- Depósito de grano de la cosechadora (0 si el vehículo no es una cosechadora)
	telemetry.tankLiters = tankLiters
	telemetry.tankCapacityL = tankCapacity
	telemetry.tankPct = tankCapacity > 0 and math.min(100, tankLiters / tankCapacity * 100) or 0
	telemetry.tankMassT = tankMassT

	SHTelemetry:computeSowingData(root, telemetry)
end

-- Sembradora (modo siembra). Todo sale de SowingMachine.lua del SDK:
--   · la semilla está en spec.fillUnitIndex o, si esa tolva está vacía, en spec.fillTypeSources[seedFillType]
--     (tolva delantera, por ejemplo); el juego gasta de la primera que tenga semilla (onStartWorkAreaProcessing).
--   · dosis nominal (L/ha) = fruitDesc.seedUsagePerSqm × 10000 × seedUsageScale × (1 + daño × DAMAGED_USAGE_INCREASE),
--     la misma cuenta que onEndWorkAreaProcessing. Precision Farming la varía por zonas (ExtendedSowingMachine): por
--     eso la GUI mide la dosis real con lo que baja la tolva y usa la nominal solo de referencia.
--   · abono: sembradoras-abonadoras (spec_fertilizingSowingMachine), depósito del pulverizador (getSprayerFillUnitIndex).
-- Sin sembradora todo queda a 0 / "". Si la sembradora usa un consumible (consumableName) no hay tolva que medir.
function SHTelemetry:computeSowingData(root, telemetry)
	telemetry.seedLiters = 0
	telemetry.seedCapacityL = 0
	telemetry.seedPct = 0
	telemetry.seedRateLHa = 0
	telemetry.seedFruitType = ""
	telemetry.seedPricePerLiter = 0
	telemetry.fertLiters = 0
	telemetry.fertCapacityL = 0
	telemetry.fertPct = 0
	telemetry.fertPricePerLiter = 0

	local sower = nil
	for _, v in pairs(root.childVehicles or {}) do
		if v.spec_sowingMachine ~= nil then sower = v break end
	end
	if sower == nil then return end
	local sp = sower.spec_sowingMachine
	local seedFT = sp.seedFillType or (FillType ~= nil and FillType.SEEDS) or nil
	local economy = g_currentMission ~= nil and g_currentMission.economyManager or nil

	-- Tolvas de semilla: la propia (aunque esté vacía, para conocer su capacidad) y las fuentes con semilla
	local level, capacity = 0, 0
	local counted = {}
	local function addUnit(veh, idx, requireSeed)
		if veh == nil or idx == nil or veh.getFillUnitCapacity == nil then return end
		counted[veh] = counted[veh] or {}
		if counted[veh][idx] then return end
		if requireSeed and (veh.getFillUnitFillType == nil or veh:getFillUnitFillType(idx) ~= seedFT) then return end
		local cap = veh:getFillUnitCapacity(idx)
		local lvl = veh:getFillUnitFillLevel(idx)
		if type(cap) == "number" and cap > 0 and cap < 1e9 then
			counted[veh][idx] = true
			capacity = capacity + cap
			if type(lvl) == "number" then level = level + lvl end
		end
	end
	if sp.consumableName == nil then
		pcall(addUnit, sower, sp.fillUnitIndex, false)
	end
	if seedFT ~= nil and type(sp.fillTypeSources) == "table" and type(sp.fillTypeSources[seedFT]) == "table" then
		for _, src in ipairs(sp.fillTypeSources[seedFT]) do
			pcall(addUnit, src.vehicle, src.fillUnitIndex, true)
		end
	end
	telemetry.seedLiters = level
	telemetry.seedCapacityL = capacity
	telemetry.seedPct = capacity > 0 and math.min(100, level / capacity * 100) or 0

	-- Semilla elegida y dosis nominal
	if type(sp.seeds) == "table" and sp.currentSeed ~= nil and g_fruitTypeManager ~= nil then
		local fruitIdx = sp.seeds[sp.currentSeed]
		local okD, desc = pcall(function() return g_fruitTypeManager:getFruitTypeByIndex(fruitIdx) end)
		if okD and desc ~= nil then
			telemetry.seedFruitType = desc.name or ""
			if type(desc.seedUsagePerSqm) == "number" then
				local rate = desc.seedUsagePerSqm * 10000 * (sp.seedUsageScale or 1)
				if sower.getVehicleDamage ~= nil and SowingMachine ~= nil and SowingMachine.DAMAGED_USAGE_INCREASE ~= nil then
					local okDm, damage = pcall(function() return sower:getVehicleDamage() end)
					if okDm and type(damage) == "number" and damage > 0 then
						rate = rate * (1 + damage * SowingMachine.DAMAGED_USAGE_INCREASE)
					end
				end
				telemetry.seedRateLHa = rate
			end
		end
	end
	if economy ~= nil and seedFT ~= nil then
		local okP, price = pcall(function() return economy:getPricePerLiter(seedFT) end)
		if okP and type(price) == "number" then telemetry.seedPricePerLiter = price end
	end

	-- Abono de las sembradoras-abonadoras
	if sower.spec_fertilizingSowingMachine ~= nil and sower.spec_sprayer ~= nil then
		local okI, idx = pcall(function()
			if sower.getSprayerFillUnitIndex ~= nil then return sower:getSprayerFillUnitIndex() end
			return sower.spec_sprayer.fillUnitIndex
		end)
		if okI and idx ~= nil then
			local okL, lvl, cap, ft = pcall(function()
				return sower:getFillUnitFillLevel(idx), sower:getFillUnitCapacity(idx), sower:getFillUnitFillType(idx)
			end)
			if okL and type(cap) == "number" and cap > 0 and cap < 1e9 then
				telemetry.fertLiters = type(lvl) == "number" and lvl or 0
				telemetry.fertCapacityL = cap
				telemetry.fertPct = math.min(100, telemetry.fertLiters / cap * 100)
				if economy ~= nil and ft ~= nil and FillType ~= nil and ft ~= FillType.UNKNOWN then
					local okP, price = pcall(function() return economy:getPricePerLiter(ft) end)
					if okP and type(price) == "number" then telemetry.fertPricePerLiter = price end
				end
			end
		end
	end
end

function SHTelemetry:captureExtendedData(vehicle, telemetry)
	if vehicle == nil then return end
	
	-- Intentar capturar datos de cada extensión
	-- Usar pcall para evitar errores si algo falla
	
	pcall(function()
		SHTelemetry:captureVehiclePositionAndRotation(vehicle, telemetry)
	end)
	
	pcall(function()
		SHTelemetry:captureWorkData(vehicle, telemetry)
	end)
	
	pcall(function()
		SHTelemetry:captureWheelData(vehicle, telemetry)
	end)

	pcall(function()
		SHTelemetry:captureContextData(vehicle, telemetry)
	end)
end

