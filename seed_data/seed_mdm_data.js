// ============================================
// Adavis AI Platform - MongoDB Initialization Script
// Destructive reset: drops and recreates the application database on each run
// ============================================

// Use docker compose init database by default (adavis_platform).
var databaseName = 'adavis_platform';
if (typeof process !== 'undefined' && process.env && process.env.MONGO_INITDB_DATABASE) {
    databaseName = process.env.MONGO_INITDB_DATABASE;
}
db = db.getSiblingDB(databaseName);

var DEFAULT_ADAVIS_PASSWORD_HASH = '$2a$10$pzWt1lCtyuKoDTX3cv6ICOvlchKgpk/OAvzZXFbiT6HrodBFtyFxe'; // Adavis@123
var DEFAULT_PERMISSION_ACTIONS = ['READ', 'WRITE', 'REVIEW', 'APPROVE', 'DEACTIVATE'];

function ensureDatabaseReady() {
    try {
        db.runCommand({ ping: 1 });
    } catch (e) {
        print('[ERROR] MongoDB is not available. Cannot initialize database.');
        throw e;
    }
}

function now() {
    return new Date();
}

function logInfo(msg) {
    print('[INFO] ' + msg);
}



function ensureUser() {
    try {
        var existing = db.getUser('admin');
        if (!existing) {
            db.createUser({
                user: 'admin',
                pwd: 'Admin123!',
                roles: [{ role: 'root', db: 'admin' }]
            });
            logInfo('Admin user created');
        } else {
            logInfo('Admin user already exists');
        }
    } catch (e) {
        if (e.codeName === 'DuplicateKey' || e.codeName === 'Unauthorized') {
            logInfo('Admin user already exists or cannot be managed from this context');
        } else {
            throw e;
        }
    }
}

function buildCollectionOptions(defaultOptions, overrideOptions) {
    var merged = Object.assign({}, defaultOptions || {});
    if (overrideOptions) {
        for (var key in overrideOptions) {
            if (overrideOptions.hasOwnProperty(key)) {
                merged[key] = overrideOptions[key];
            }
        }
    }
    return merged;
}

function runIiotSeedScript() {
    var seedScriptPaths = [
        '/seed_data/seed_data_iiot_file.js',
        '/docker-entrypoint-initdb.d/seed_data_iiot_file.js',
        './seed_data/seed_data_iiot_file.js',
        '/seed/seed_data_iiot_file.js',
        './docker/seed_data_iiot_file.js'
    ];

    for (var i = 0; i < seedScriptPaths.length; i++) {
        try {
            var seedScriptPath = seedScriptPaths[i];
            load(seedScriptPath);
            logInfo('Loaded IIOT seed script from ' + seedScriptPath);
            return true;
        } catch (e) {
            // Check next candidate path
        }
    }

    logInfo('IIOT equipment and parameters are synchronized dynamically via ingestion services (master_data_sync).');
    return false;
}

function applyCollectionValidation(name, options) {
    if (!options || !options.validator) {
        return;
    }
    try {
        db.runCommand({
            collMod: name,
            validator: options.validator,
            validationLevel: options.validationLevel || 'moderate',
            validationAction: options.validationAction || 'error'
        });
        logInfo('Applied validator to collection: ' + name);
    } catch (e) {
        if (e.codeName === 'NamespaceNotFound') {
            return;
        }
        throw e;
    }
}

var collectionOptions = {
    mdm_tenants: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['tenantId', 'companyName', 'companyCode', 'isActive'],
                properties: {
                    tenantId: { bsonType: 'string' },
                    companyName: { bsonType: 'string' },
                    companyCode: { bsonType: 'string' },
                    isActive: { bsonType: 'bool' }
                }
            }
        },
        validationLevel: 'moderate',
        validationAction: 'error'
    },
    mdm_plants: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['plantId', 'tenantId', 'plantName', 'plantCode', 'isActive'],
                properties: {
                    plantId: { bsonType: 'string' },
                    tenantId: { bsonType: 'string' },
                    plantName: { bsonType: 'string' },
                    plantCode: { bsonType: 'string' },
                    isActive: { bsonType: 'bool' }
                }
            }
        }
    },
    mdm_blocks: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['tenantId', 'plantId', 'blockCode', 'blockName', 'isActive'],
                properties: {
                    tenantId: { bsonType: 'string' },
                    plantId: { bsonType: 'string' },
                    blockCode: { bsonType: 'string' },
                    blockName: { bsonType: 'string' },
                    isActive: { bsonType: 'bool' }
                }
            }
        }
    },
    mdm_areas: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['tenantId', 'plantId', 'blockId', 'areaCode', 'areaName', 'isActive'],
                properties: {
                    tenantId: { bsonType: 'string' },
                    plantId: { bsonType: 'string' },
                    blockId: {},
                    areaCode: { bsonType: 'string' },
                    areaName: { bsonType: 'string' },
                    isActive: { bsonType: 'bool' }
                }
            }
        }
    },
    mdm_rooms: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['roomId', 'tenantId', 'plantId', 'areaId', 'roomCode', 'roomName', 'isActive'],
                properties: {
                    roomId: { bsonType: 'string' },
                    tenantId: { bsonType: 'string' },
                    plantId: { bsonType: 'string' },
                    areaId: {},
                    roomCode: { bsonType: 'string' },
                    roomName: { bsonType: 'string' },
                    isActive: { bsonType: 'bool' }
                }
            }
        }
    },
    mdm_departments: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['departmentId', 'tenantId', 'plantId', 'departmentCode', 'departmentName', 'path', 'isActive'],
                properties: {
                    departmentId: { bsonType: 'string' },
                    tenantId: { bsonType: 'string' },
                    plantId: { bsonType: 'string' },
                    departmentCode: { bsonType: 'string' },
                    departmentName: { bsonType: 'string' },
                    path: { bsonType: 'string' },
                    isActive: { bsonType: 'bool' }
                }
            }
        }
    },
    mdm_user_profiles: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['userId', 'userTrackId', 'tenantId', 'firstName', 'lastName', 'isActive', 'isBlocked', 'isExternal'],
                properties: {
                    userId: { bsonType: 'string' },
                    userTrackId: { bsonType: 'string' },
                    tenantId: { bsonType: 'string' },
                    firstName: { bsonType: 'string' },
                    lastName: { bsonType: 'string' },
                    email: { bsonType: 'string' },
                    phoneNumber: { bsonType: 'string' },
                    isActive: { bsonType: 'bool' },
                    isBlocked: { bsonType: 'bool' },
                    isExternal: { bsonType: 'bool' }
                }
            }
        }
    },
    auth_users: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['userId', 'status', 'isLocked', 'failedAttempts'],
                properties: {
                    userId: { bsonType: 'string' },
                    email: { bsonType: 'string' },
                    status: { bsonType: 'string' },
                    isLocked: { bsonType: 'bool' },
                    failedAttempts: { bsonType: ['int', 'long', 'double'] }
                }
            }
        }
    },
    mdm_user_auth_credentials: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['userId', 'passwordHash'],
                properties: {
                    userId: { bsonType: 'string' },
                    email: { bsonType: 'string' },
                    passwordHash: { bsonType: 'string' },
                    mustChangePassword: { bsonType: 'bool' },
                    passwordUpdatedAt: { bsonType: 'date' }
                }
            }
        }
    },
    mdm_password_policies: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['tenantId'],
                properties: {
                    tenantId: { bsonType: 'string' }
                }
            }
        }
    },
    mdm_user_groups: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['groupId', 'tenantId', 'groupCode', 'groupName', 'isActive'],
                properties: {
                    groupId: { bsonType: 'string' },
                    tenantId: { bsonType: 'string' },
                    groupCode: { bsonType: 'string' },
                    groupName: { bsonType: 'string' },
                    isActive: { bsonType: 'bool' }
                }
            }
        }
    },
    mdm_user_context_assignments: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['assignmentId', 'tenantId', 'isActive'],
                properties: {
                    assignmentId: { bsonType: 'string' },
                    tenantId: { bsonType: 'string' },
                    userId: { bsonType: ['string', 'null'] },
                    groupId: { bsonType: ['string', 'null'] },
                    plantId: { bsonType: ['string', 'null'] },
                    departmentId: { bsonType: ['string', 'null'] },
                    isActive: { bsonType: 'bool' }
                }
            }
        }
    },
    mdm_user_assignments_to_user_groups: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['userId', 'groupId', 'isActive', 'assignedAt', 'assignedBy'],
                properties: {
                    userId: { bsonType: 'string' },
                    groupId: { bsonType: 'string' },
                    isActive: { bsonType: 'bool' },
                    assignedAt: { bsonType: 'date' },
                    assignedBy: { bsonType: 'string' }
                }
            }
        }
    },
    mdm_role_assignments_to_user_groups: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['groupId', 'roleId', 'isActive', 'assignedAt', 'assignedBy'],
                properties: {
                    groupId: { bsonType: 'string' },
                    roleId: { bsonType: 'string' },
                    isActive: { bsonType: 'bool' },
                    assignedAt: { bsonType: 'date' },
                    assignedBy: { bsonType: 'string' }
                }
            }
        }
    },
    mdm_user_sessions: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['userId', 'refreshToken', 'expiresAt', 'isActive'],
                properties: {
                    sessionId: { bsonType: 'string' },
                    tenantId: { bsonType: 'string' },
                    userId: { bsonType: 'string' },
                    refreshToken: { bsonType: 'string' },
                    deviceInfo: { bsonType: 'string' },
                    ipAddress: { bsonType: 'string' },
                    expiresAt: { bsonType: 'date' },
                    lastActivityAt: { bsonType: 'date' },
                    isActive: { bsonType: 'bool' }
                }
            }
        }
    },
    login_history: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['tenantId', 'userId', 'status', 'timestamp'],
                properties: {
                    tenantId: { bsonType: 'string' },
                    userId: { bsonType: 'string' },
                    status: { bsonType: 'string' },
                    timestamp: { bsonType: 'date' }
                }
            }
        }
    },
    mdm_roles: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['roleId', 'tenantId', 'roleCode', 'roleName', 'isActive'],
                properties: {
                    roleId: { bsonType: 'string' },
                    tenantId: { bsonType: 'string' },
                    roleCode: { bsonType: 'string' },
                    roleName: { bsonType: 'string' },
                    isActive: { bsonType: 'bool' }
                }
            }
        }
    },
    mdm_modules: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['moduleId', 'moduleCode', 'moduleName', 'displayOrder', 'isActive'],
                properties: {
                    moduleId: { bsonType: 'string' },
                    moduleCode: { bsonType: 'string' },
                    moduleName: { bsonType: 'string' },
                    displayOrder: { bsonType: ['int', 'long', 'double'] },
                    isActive: { bsonType: 'bool' }
                }
            }
        }
    },
    mdm_screens: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['screenId', 'moduleId', 'moduleCode', 'screenCode', 'screenName', 'displayOrder', 'isActive'],
                properties: {
                    screenId: { bsonType: 'string' },
                    moduleId: { bsonType: 'string' },
                    moduleCode: { bsonType: 'string' },
                    screenCode: { bsonType: 'string' },
                    screenName: { bsonType: 'string' },
                    displayOrder: { bsonType: ['int', 'long', 'double'] },
                    isActive: { bsonType: 'bool' }
                }
            }
        }
    },
    mdm_features: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['featureId', 'moduleId', 'moduleCode', 'screenId', 'screenCode', 'featureCode', 'featureName', 'displayOrder', 'isActive'],
                properties: {
                    featureId: { bsonType: 'string' },
                    moduleId: { bsonType: 'string' },
                    moduleCode: { bsonType: 'string' },
                    screenId: { bsonType: 'string' },
                    screenCode: { bsonType: 'string' },
                    featureCode: { bsonType: 'string' },
                    featureName: { bsonType: 'string' },
                    displayOrder: { bsonType: ['int', 'long', 'double'] },
                    isActive: { bsonType: 'bool' }
                }
            }
        }
    },
    mdm_role_permissions: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['roleId', 'moduleId', 'version', 'isActive', 'screenPermissions'],
                properties: {
                    tenantId: { bsonType: 'string' },
                    roleId: { bsonType: 'string' },
                    moduleId: { bsonType: 'string' },
                    version: { bsonType: ['int', 'long', 'double'] },
                    isActive: { bsonType: 'bool' },
                    effectiveFrom: { bsonType: 'date' },
                    screenPermissions: {
                        bsonType: 'array'
                    }
                }
            }
        }
    },
    iiot_assets: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['assetId', 'tenantId', 'plantId', 'roomId', 'assetCode', 'assetName', 'isActive'],
                properties: {
                    assetId: { bsonType: 'string' },
                    tenantId: { bsonType: 'string' },
                    plantId: { bsonType: 'string' },
                    roomId: {},
                    assetCode: { bsonType: 'string' },
                    assetName: { bsonType: 'string' },
                    isActive: { bsonType: 'bool' }
                }
            }
        }
    },
    iiot_asset_tags: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['tagId', 'tenantId', 'assetId', 'assetCode', 'tagCode', 'tagName', 'isActive'],
                properties: {
                    tagId: { bsonType: 'string' },
                    tenantId: { bsonType: 'string' },
                    assetId: {},
                    assetCode: { bsonType: 'string' },
                    tagCode: { bsonType: 'string' },
                    tagName: { bsonType: 'string' },
                    isActive: { bsonType: 'bool' }
                }
            }
        }
    },
    iiot_tag_thresholds: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['thresholdId', 'tenantId', 'plantId', 'assetId', 'tagId', 'tagCode', 'condition', 'isActive'],
                properties: {
                    thresholdId: { bsonType: 'string' },
                    tenantId: { bsonType: 'string' },
                    plantId: { bsonType: 'string' },
                    assetId: {},
                    tagId: {},
                    tagCode: { bsonType: 'string' },
                    condition: { bsonType: 'string' },
                    isActive: { bsonType: 'bool' }
                }
            }
        }
    },
    iiot_asset_states: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['assetId', 'tagCode', 'timestamp'],
                properties: {
                    assetId: { bsonType: 'string' },
                    tagCode: { bsonType: 'string' },
                    timestamp: { bsonType: 'date' }
                }
            }
        }
    },
    mdm_licenses: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['licenseKey', 'modules', 'maxUsers', 'currentUsers', 'status', 'isDeleted'],
                properties: {
                    tenantId: { bsonType: 'string' },
                    licenseId: { bsonType: 'string' },
                    licenseKey: { bsonType: 'string' },
                    modules: { bsonType: 'array' },
                    maxUsers: { bsonType: ['int', 'long', 'double'] },
                    currentUsers: { bsonType: ['int', 'long', 'double'] },
                    status: { bsonType: 'string' },
                    isDeleted: { bsonType: 'bool' }
                }
            }
        }
    },
    mdm_licence_history: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['licenseId', 'action', 'performedAt'],
                properties: {
                    licenseId: { bsonType: 'string' },
                    action: { bsonType: 'string' },
                    beforeStatus: { bsonType: 'string' },
                    afterStatus: { bsonType: 'string' },
                    beforeMaxUsers: { bsonType: ['int', 'long', 'double'] },
                    afterMaxUsers: { bsonType: ['int', 'long', 'double'] },
                    beforeModules: { bsonType: 'array' },
                    afterModules: { bsonType: 'array' },
                    beforeExpiry: { bsonType: 'date' },
                    afterExpiry: { bsonType: 'date' },
                    reason: { bsonType: 'string' },
                    performedBy: { bsonType: 'string' },
                    performedAt: { bsonType: 'date' }
                }
            }
        }
    },
    dms_documents: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['documentId', 'tenantId'],
                properties: {
                    documentId: { bsonType: 'string' },
                    tenantId: { bsonType: 'string' }
                }
            }
        }
    },
    mdm_audit_trails: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['action', 'timestamp'],
                properties: {
                    tenantId: { bsonType: 'string' },
                    userId: { bsonType: 'string' },
                    action: { bsonType: 'string' },
                    timestamp: { bsonType: 'date' }
                }
            }
        }
    },
    id_sequences: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['sequenceName', 'currentValue'],
                properties: {
                    sequenceName: { bsonType: 'string' },
                    currentValue: { bsonType: ['int', 'long', 'double'] }
                }
            }
        }
    },
    id_sequence_mappings: {
        validator: {
            $jsonSchema: {
                bsonType: 'object',
                required: ['sequenceName', 'collectionName', 'fieldName', 'prefix', 'padLength', 'isActive'],
                properties: {
                    sequenceName: { bsonType: 'string' },
                    collectionName: { bsonType: 'string' },
                    fieldName: { bsonType: 'string' },
                    prefix: { bsonType: 'string' },
                    padLength: { bsonType: ['int', 'long', 'double'] },
                    isActive: { bsonType: 'bool' }
                }
            }
        }
    }
};

function ensureCollection(name, options) {
    var effectiveOptions = buildCollectionOptions(collectionOptions[name], options);
    if (db.getCollectionNames().indexOf(name) === -1) {
        db.createCollection(name, effectiveOptions || {});
        logInfo('Created collection: ' + name);
        return;
    }
    applyCollectionValidation(name, effectiveOptions);
}

function ensureIndex(collectionName, spec, options) {
    try {
        db.getCollection(collectionName).createIndex(spec, options || {});
    } catch (e) {
        if (e.codeName === 'IndexOptionsConflict' || e.codeName === 'IndexKeySpecsConflict') {
            logInfo('Index already exists with different options on ' + collectionName + ', skipping');
        } else {
            throw e;
        }
    }
}

function dropIndexIfExists(collectionName, indexName) {
    try {
        var indexes = db.getCollection(collectionName).getIndexes();
        for (var i = 0; i < indexes.length; i++) {
            if (indexes[i].name === indexName) {
                db.getCollection(collectionName).dropIndex(indexName);
                logInfo('Dropped index: ' + collectionName + '.' + indexName);
                return;
            }
        }
    } catch (e) {
        if (e.codeName === 'NamespaceNotFound' || e.codeName === 'IndexNotFound') {
            return;
        }
        throw e;
    }
}

function withTimestamps(doc) {
    var out = Object.assign({}, doc);
    if (!out.createdAt) {
        out.createdAt = now();
    }
    out.updatedAt = now();
    return out;
}

function upsertOne(collectionName, filter, doc) {
    var payload = withTimestamps(doc);
    var setPayload = Object.assign({}, payload);
    delete setPayload.createdAt;
    db.getCollection(collectionName).updateOne(
        filter,
        {
            $set: setPayload,
            $setOnInsert: { createdAt: payload.createdAt }
        },
        { upsert: true }
    );
}

function upsertMany(collectionName, items, keyField) {
    for (var i = 0; i < items.length; i++) {
        var item = items[i];
        var key = item[keyField];
        if (key === undefined || key === null) {
            continue;
        }
        var filter = {};
        filter[keyField] = key;
        upsertOne(collectionName, filter, item);
    }
}

function upsertManyWithAutoId(collectionName, items, keyField, sequenceConfig) {
    for (var i = 0; i < items.length; i++) {
        var item = Object.assign({}, items[i]);
        if ((item[keyField] === undefined || item[keyField] === null || item[keyField] === '') && sequenceConfig) {
            item[keyField] = nextBusinessId(
                sequenceConfig.sequenceName,
                sequenceConfig.prefix,
                sequenceConfig.padLength || 4
            );
        }

        var key = item[keyField];
        if (key === undefined || key === null || key === '') {
            continue;
        }

        var filter = {};
        filter[keyField] = key;
        upsertOne(collectionName, filter, item);
    }
}

function parseNumericSuffix(value, prefix) {
    if (!value || typeof value !== 'string') {
        return -1;
    }
    var pattern = new RegExp('^' + prefix + '-(\\d+)$');
    var match = value.match(pattern);
    if (!match || match.length < 2) {
        return -1;
    }
    return parseInt(match[1], 10);
}

function toPaddedId(prefix, numberValue, padLength) {
    var num = Number(numberValue || 0);
    var numStr = String(num);
    while (numStr.length < padLength) {
        numStr = '0' + numStr;
    }
    return prefix + '-' + numStr;
}

function nextSequenceValue(sequenceName) {
    db.getCollection('id_sequences').updateOne(
        { sequenceName: sequenceName },
        {
            $inc: { currentValue: 1 },
            $set: { updatedAt: now() },
            $setOnInsert: { createdAt: now() }
        },
        { upsert: true }
    );
    var current = db.getCollection('id_sequences').findOne({ sequenceName: sequenceName });
    return current && current.currentValue ? current.currentValue : 1;
}

function nextBusinessId(sequenceName, prefix, padLength) {
    return toPaddedId(prefix, nextSequenceValue(sequenceName), padLength || 4);
}

function initializeSequence(def) {
    var sequenceName = def.sequenceName;
    var collectionName = def.collectionName;
    var fieldName = def.fieldName;
    var prefix = def.prefix;
    var padLength = def.padLength || 4;

    var currentMax = 0;
    var projection = {};
    projection[fieldName] = 1;
    db.getCollection(collectionName)
        .find({}, projection)
        .forEach(function (doc) {
            var candidate = parseNumericSuffix(doc[fieldName], prefix);
            if (candidate > currentMax) {
                currentMax = candidate;
            }
        });

    if (def.seedValues && def.seedValues.length > 0) {
        for (var i = 0; i < def.seedValues.length; i++) {
            var seededCandidate = parseNumericSuffix(def.seedValues[i], prefix);
            if (seededCandidate > currentMax) {
                currentMax = seededCandidate;
            }
        }
    }

    upsertOne('id_sequence_mappings', { sequenceName: sequenceName }, {
        sequenceName: sequenceName,
        collectionName: collectionName,
        fieldName: fieldName,
        prefix: prefix,
        padLength: padLength,
        sampleNextValue: toPaddedId(prefix, currentMax + 1, padLength),
        isActive: true
    });

    db.getCollection('id_sequences').updateOne(
        { sequenceName: sequenceName },
        {
            $set: {
                sequenceName: sequenceName,
                collectionName: collectionName,
                fieldName: fieldName,
                prefix: prefix,
                padLength: padLength,
                currentValue: currentMax,
                updatedAt: now()
            },
            $setOnInsert: {
                createdAt: now()
            }
        },
        { upsert: true }
    );
}

function buildRolePermissionDocument(tenantId, roleId, moduleId, screens, features) {
    var screenPermissions = [];
    for (var i = 0; i < screens.length; i++) {
        var screen = screens[i];
        if (screen.moduleId !== moduleId) {
            continue;
        }
        var featurePermissions = [];
        for (var j = 0; j < features.length; j++) {
            var feature = features[j];
            if (feature.screenId === screen.screenId) {
                featurePermissions.push({
                    featureId: feature.featureId,
                    actions: DEFAULT_PERMISSION_ACTIONS
                });
            }
        }
        screenPermissions.push({
            screenId: screen.screenId,
            actions: DEFAULT_PERMISSION_ACTIONS,
            featurePermissions: featurePermissions
        });
    }

    return {
        tenantId: tenantId,
        roleId: roleId,
        moduleId: moduleId,
        version: 1,
        isActive: true,
        effectiveFrom: ISODate('2026-03-01T00:00:00Z'),
        effectiveTo: null,
        screenPermissions: screenPermissions
    };
}

print('========================================');
print('Initializing Adavis Platform Database');
print('========================================');
print('Target database: ' + databaseName);

ensureDatabaseReady();
ensureUser();

var collections = [
    'mdm_tenants',
    'mdm_plants',
    'mdm_blocks',
    'mdm_areas',
    'mdm_rooms',
    'mdm_departments',
    'mdm_user_profiles',
    'auth_users',
    'mdm_user_auth_credentials',
    'mdm_password_policies',
    'mdm_user_groups',
    'mdm_user_context_assignments',
    'mdm_user_sessions',
    'login_history',
    'mdm_roles',
    'mdm_modules',
    'mdm_screens',
    'mdm_features',
    'mdm_role_permissions',
    'mdm_user_assignments_to_user_groups',
    'mdm_role_assignments_to_user_groups',
    'iiot_assets',
    'iiot_asset_tags',
    'iiot_tag_thresholds',
    'iiot_asset_states',
    'mdm_licenses',
    'mdm_licence_history',
    'dms_documents',
    'mdm_audit_trails',
    'id_sequences',
    'id_sequence_mappings'
];

for (var c = 0; c < collections.length; c++) {
    ensureCollection(collections[c]);
}

// sample_collections defines iiot_telemetry as time-series style
ensureCollection('iiot_telemetry', {
    timeseries: {
        timeField: 'timestamp',
        metaField: 'metaField',
        granularity: 'seconds'
    }
});

logInfo('Creating indexes...');

ensureIndex('mdm_tenants', { tenantId: 1 }, { unique: true });
dropIndexIfExists('mdm_tenants', 'domain_1');
ensureIndex('mdm_tenants', { domain: 1 }, {
    unique: true,
    partialFilterExpression: {
        domain: { $exists: true, $type: 'string', $gt: '' }
    }
});
dropIndexIfExists('mdm_tenants', 'companyCode_1');
ensureIndex('mdm_tenants', { companyCode: 1 }, {
    unique: true,
    partialFilterExpression: {
        companyCode: { $exists: true, $type: 'string', $gt: '' }
    }
});

ensureIndex('mdm_plants', { plantId: 1 }, { unique: true });
ensureIndex('mdm_plants', { tenantId: 1, plantCode: 1 }, { unique: true });

ensureIndex('mdm_blocks', { tenantId: 1, blockCode: 1 }, { unique: true });
ensureIndex('mdm_areas', { tenantId: 1, areaCode: 1 }, { unique: true });
ensureIndex('mdm_areas', { blockId: 1 });
ensureIndex('mdm_rooms', { tenantId: 1, roomCode: 1 }, { unique: true });
ensureIndex('mdm_rooms', { areaId: 1 });

ensureIndex('auth_users', { userId: 1 }, { unique: true });
dropIndexIfExists('auth_users', 'username_1');
ensureIndex('auth_users', { username: 1 }, {
    unique: true,
    partialFilterExpression: {
        username: { $exists: true, $type: 'string', $gt: '' }
    }
});
dropIndexIfExists('auth_users', 'email_1');
ensureIndex('auth_users', { email: 1 }, {
    unique: true,
    partialFilterExpression: {
        email: { $exists: true, $type: 'string', $gt: '' }
    }
});

ensureIndex('mdm_user_auth_credentials', { userId: 1 }, { unique: true });
ensureIndex('mdm_user_auth_credentials', { email: 1 });

ensureIndex('mdm_password_policies', { tenantId: 1 }, { unique: true });

ensureIndex('mdm_user_groups', { groupId: 1 }, { unique: true });
ensureIndex('mdm_user_groups', { tenantId: 1, groupCode: 1 }, { unique: true });
ensureIndex('mdm_user_groups', { tenantId: 1 });

ensureIndex('mdm_user_context_assignments', { assignmentId: 1 }, { unique: true });
dropIndexIfExists('mdm_user_context_assignments', 'tenantId_1_userId_1_plantId_1_departmentId_1_groupId_1');
ensureIndex('mdm_user_context_assignments', { tenantId: 1, userId: 1, plantId: 1, departmentId: 1, groupId: 1 });
ensureIndex('mdm_user_context_assignments', { plantId: 1, departmentId: 1 });

ensureIndex('mdm_user_assignments_to_user_groups', { userId: 1, groupId: 1 }, { unique: true });
ensureIndex('mdm_user_assignments_to_user_groups', { userId: 1 });
ensureIndex('mdm_user_assignments_to_user_groups', { groupId: 1 });

ensureIndex('mdm_role_assignments_to_user_groups', { groupId: 1, roleId: 1 }, { unique: true });
ensureIndex('mdm_role_assignments_to_user_groups', { groupId: 1 });
ensureIndex('mdm_role_assignments_to_user_groups', { roleId: 1 });

ensureIndex('mdm_user_lifecycle_requests', { requestId: 1 }, { unique: true });
ensureIndex('mdm_user_lifecycle_requests', { tenantId: 1, targetUserId: 1 });
ensureIndex('mdm_user_lifecycle_requests', { requestStatus: 1 });

dropIndexIfExists('mdm_user_sessions', 'sessionId_1');
ensureIndex('mdm_user_sessions', { refreshToken: 1 }, { unique: true });
ensureIndex('mdm_user_sessions', { userId: 1, isActive: 1 });
ensureIndex('mdm_user_sessions', { isActive: 1, expiresAt: 1 });
ensureIndex('mdm_user_sessions', { expiresAt: 1 }, { expireAfterSeconds: 0 });

ensureIndex('login_history', { tenantId: 1, userId: 1, timestamp: -1 });
ensureIndex('login_history', { tenantId: 1, status: 1, timestamp: -1 });

ensureIndex('mdm_roles', { roleId: 1 }, { unique: true });
dropIndexIfExists('mdm_roles', 'tenantId_1_roleCode_1');
ensureIndex('mdm_roles', { tenantId: 1, roleCode: 1 }, {
    unique: true,
    partialFilterExpression: {
        roleCode: { $exists: true, $type: 'string', $gt: '' }
    }
});
ensureIndex('mdm_roles', { tenantId: 1 });

ensureIndex('mdm_modules', { moduleId: 1 }, { unique: true });
ensureIndex('mdm_modules', { moduleCode: 1 }, { unique: true });

ensureIndex('mdm_screens', { screenId: 1 }, { unique: true });
ensureIndex('mdm_screens', { screenCode: 1 }, { unique: true });
ensureIndex('mdm_screens', { moduleId: 1 });
ensureIndex('mdm_screens', { moduleCode: 1 });

ensureIndex('mdm_features', { featureId: 1 }, { unique: true });
ensureIndex('mdm_features', { featureCode: 1 }, { unique: true });
ensureIndex('mdm_features', { screenId: 1 });
ensureIndex('mdm_features', { moduleCode: 1, screenCode: 1 });

ensureIndex('mdm_role_permissions', { roleId: 1 });
ensureIndex('mdm_role_permissions', { moduleId: 1 });
ensureIndex('mdm_role_permissions', { roleId: 1, moduleId: 1, version: 1 }, { unique: true });

ensureIndex('mdm_print_permissions', { tenantId: 1, targetType: 1, targetId: 1, module: 1, reportType: 1 });
ensureIndex('mdm_print_delegations', { tenantId: 1, delegateeId: 1, isActive: 1 });
ensureIndex('mdm_print_audit_logs', { tenantId: 1, timestamp: -1 });
ensureIndex('mdm_print_audit_logs', { userId: 1, timestamp: -1 });

ensureIndex('iiot_assets', { tenantId: 1, assetCode: 1 }, { unique: true });
ensureIndex('iiot_asset_tags', { tenantId: 1, assetCode: 1, tagCode: 1 }, { unique: true });
ensureIndex('iiot_tag_thresholds', { tenantId: 1, plantId: 1, thresholdId: 1 }, { unique: true });
ensureIndex('iiot_asset_states', { assetId: 1, tagCode: 1 }, { unique: true });
ensureIndex('iiot_asset_states', { timestamp: -1 });
ensureIndex('iiot_telemetry', { 'metaField.tenantId': 1, 'metaField.tagId': 1, timestamp: -1 });

dropIndexIfExists('mdm_licenses', 'tenantId_1');
dropIndexIfExists('mdm_licenses', 'licenseKey_1');
ensureIndex('mdm_licenses', { licenseKey: 1 }, {
    unique: true,
    partialFilterExpression: {
        licenseKey: { $exists: true, $type: 'string', $gt: '' }
    }
});
ensureIndex('mdm_licenses', { 'metadata.tenantId': 1 });
ensureIndex('mdm_licence_history', { tenantId: 1, timestamp: -1 });

ensureIndex('dms_documents', { documentId: 1 }, { unique: true });
ensureIndex('dms_documents', { tenantId: 1, plantId: 1 });
ensureIndex('dms_documents', { sha256Checksum: 1 });

ensureIndex('mdm_audit_trails', { tenantId: 1, plantId: 1, action: 1, timestamp: -1 });
ensureIndex('mdm_audit_trails', { tenantId: 1, userId: 1, timestamp: -1 });

ensureIndex('mdm_user_profiles', { userId: 1 }, { unique: true });
ensureIndex('mdm_user_profiles', { userTrackId: 1 }, { unique: true });
dropIndexIfExists('mdm_user_profiles', 'username_1');
ensureIndex('mdm_user_profiles', { username: 1 }, {
    unique: true,
    partialFilterExpression: {
        username: { $exists: true, $type: 'string', $gt: '' }
    }
});
dropIndexIfExists('mdm_user_profiles', 'email_1');
ensureIndex('mdm_user_profiles', { email: 1 }, {
    unique: true,
    partialFilterExpression: {
        email: { $exists: true, $type: 'string', $gt: '' }
    }
});
ensureIndex('mdm_user_profiles', { tenantId: 1 });
ensureIndex('mdm_user_profiles', { tenantId: 1, userId: 1 }, { unique: true });

ensureIndex('mdm_departments', { departmentId: 1 }, { unique: true });
ensureIndex('mdm_departments', { tenantId: 1, plantId: 1, departmentCode: 1 }, { unique: true });
ensureIndex('mdm_departments', { parentDepartmentId: 1 });
ensureIndex('mdm_departments', { path: 1 });
ensureIndex('mdm_departments', { isActive: 1 });

ensureIndex('id_sequences', { sequenceName: 1 }, { unique: true });
ensureIndex('id_sequence_mappings', { sequenceName: 1 }, { unique: true });
ensureIndex('id_sequence_mappings', { collectionName: 1, fieldName: 1 }, { unique: true });

logInfo('Seeding default data...');

var manufacturingBlockId = "BLK-PB1";
var utilityBlockId = "BLK-0003";
var qualityControlBlockId = "BLK-0004";

var dispensingAreaId = "AREA-GRAN";
var compressionAreaId = "AREA-COMP";
var packingAreaId = "AREA-0001";
var rawMaterialAreaId = "AREA-0004";
var finishedGoodsAreaId = "AREA-0005";
var purifiedWaterAreaId = "AREA-0006";
var hvacAreaId = "AREA-0007";
var chemicalTestingAreaId = "AREA-0008";
var microbiologyAreaId = "AREA-0009";
var assetObjectId = "AREA-0010";
var tagObjectId = "AREA-0011";

var plantHierarchyConfig = {
    'PLNT-0001': {
        blocks: [
            {
                blockId: manufacturingBlockId,
                blockCode: 'PB1',
                blockName: 'Production Block 1',
                displayOrder: 1
            }
        ],
        areas: [
            { areaId: 'AREA-GRAN', blockId: manufacturingBlockId, areaCode: 'GRAN', areaName: 'Granulation Area', displayOrder: 1 },
            { areaId: 'AREA-BLEND', blockId: manufacturingBlockId, areaCode: 'BLEND', areaName: 'Blending Area', displayOrder: 2 },
            { areaId: 'AREA-COMP', blockId: manufacturingBlockId, areaCode: 'COMP', areaName: 'Compression Area', displayOrder: 3 },
            { areaId: 'AREA-COAT', blockId: manufacturingBlockId, areaCode: 'COAT', areaName: 'Coating Area', displayOrder: 4 }
        ],
        rooms: [
            { roomId: 'ROOM-GRAN', areaId: 'AREA-GRAN', roomCode: 'GRAN-RM', roomName: 'Granulation Room', classification: 'ISO_8' },
            { roomId: 'ROOM-DRY', areaId: 'AREA-GRAN', roomCode: 'DRY-RM', roomName: 'Drying Room', classification: 'ISO_8' },
            { roomId: 'ROOM-BLEND', areaId: 'AREA-BLEND', roomCode: 'BLEND-RM', roomName: 'Blending Room', classification: 'ISO_8' },
            { roomId: 'ROOM-COMP', areaId: 'AREA-COMP', roomCode: 'COMP-RM', roomName: 'Compression Room', classification: 'ISO_7' },
            { roomId: 'ROOM-COAT', areaId: 'AREA-COAT', roomCode: 'COAT-RM', roomName: 'Coating Room', classification: 'ISO_7' }
        ]
    }
};
db.mdm_tenants.updateOne(
    {
        tenantId: 'TNT-0001'
    },
    {
        $set: {
            companyName: 'Aurobindo Pharma Limited (APL)',
            companyCode: 'APL',
            isActive: true,
            updatedAt: ISODate()
        },
        $setOnInsert: {
            _description: 'Master registry for root tenant corporate entities on the platform.',
            createdAt: ISODate('2026-01-15T08:00:00Z')
        }
    },
    {
        upsert: true
    }
);

// Plant 1 - Formulation Plant
db.mdm_plants.updateOne(
    {
        plantId: 'PLNT-0001'
    },
    {
        $set: {
            tenantId: 'TNT-0001',
            plantName: 'Unit-VII (OSD Formulations)',
            plantCode: 'UNIT-07',
            type: 'Manufacturing',
            address: {
                street: 'Plot No. 25, Pharma City',
                city: 'Hyderabad',
                state: 'Telangana',
                zipCode: '500078',
                country: 'India'
            },
            timezone: 'Asia/Kolkata',
            isActive: true,
            updatedAt: ISODate()
        },
        $setOnInsert: {
            createdAt: ISODate('2026-01-15T08:00:00Z')
        }
    },
    {
        upsert: true
    }
);

db.mdm_plants.deleteMany({ tenantId: 'TNT-0001', plantId: { $ne: 'PLNT-0001' } });

upsertManyWithAutoId('mdm_departments', [
    {
        departmentId: 'DEP-0001',
        tenantId: 'TNT-0001',
        plantId: 'PLNT-0001',
        departmentCode: 'PLT-OPS',
        departmentName: 'Plant Operations',
        level: 1,
        parentDepartmentId: null,
        path: 'DEP-0001',
        isActive: true
    },
    {
        departmentId: 'DEP-0002',
        tenantId: 'TNT-0001',
        plantId: 'PLNT-0001',
        departmentCode: 'PROD',
        departmentName: 'Production',
        level: 2,
        parentDepartmentId: 'DEP-0001',
        path: 'DEP-0001/DEP-0002',
        isActive: true
    },
    {
        departmentId: 'DEP-0003',
        tenantId: 'TNT-0001',
        plantId: 'PLNT-0001',
        departmentCode: 'WH',
        departmentName: 'Warehouse',
        level: 2,
        parentDepartmentId: 'DEP-0001',
        path: 'DEP-0001/DEP-0003',
        isActive: true
    },
    {
        departmentId: 'DEP-0004',
        tenantId: 'TNT-0001',
        plantId: 'PLNT-0001',
        departmentCode: 'SCM',
        departmentName: 'Supply Chain',
        level: 2,
        parentDepartmentId: 'DEP-0001',
        path: 'DEP-0001/DEP-0004',
        isActive: true
    },
    {
        departmentId: 'DEP-0005',
        tenantId: 'TNT-0001',
        plantId: 'PLNT-0001',
        departmentCode: 'QUAL',
        departmentName: 'Quality Systems',
        level: 1,
        parentDepartmentId: null,
        path: 'DEP-0005',
        isActive: true
    },
    {
        departmentId: 'DEP-0006',
        tenantId: 'TNT-0001',
        plantId: 'PLNT-0001',
        departmentCode: 'QA',
        departmentName: 'Quality Assurance',
        level: 2,
        parentDepartmentId: 'DEP-0005',
        path: 'DEP-0005/DEP-0006',
        isActive: true
    },
    {
        departmentId: 'DEP-0007',
        tenantId: 'TNT-0001',
        plantId: 'PLNT-0001',
        departmentCode: 'QC',
        departmentName: 'Quality Control',
        level: 2,
        parentDepartmentId: 'DEP-0005',
        path: 'DEP-0005/DEP-0007',
        isActive: true
    },
    {
        departmentId: 'DEP-0008',
        tenantId: 'TNT-0001',
        plantId: 'PLNT-0001',
        departmentCode: 'COMP',
        departmentName: 'Compliance',
        level: 2,
        parentDepartmentId: 'DEP-0005',
        path: 'DEP-0005/DEP-0008',
        isActive: true
    },
    {
        departmentId: 'DEP-0009',
        tenantId: 'TNT-0001',
        plantId: 'PLNT-0001',
        departmentCode: 'DOC',
        departmentName: 'Document Control',
        level: 2,
        parentDepartmentId: 'DEP-0005',
        path: 'DEP-0005/DEP-0009',
        isActive: true
    },
    {
        departmentId: 'DEP-0010',
        tenantId: 'TNT-0001',
        plantId: 'PLNT-0001',
        departmentCode: 'TECH',
        departmentName: 'Technical Services',
        level: 1,
        parentDepartmentId: null,
        path: 'DEP-0010',
        isActive: true
    },
    {
        departmentId: 'DEP-0011',
        tenantId: 'TNT-0001',
        plantId: 'PLNT-0001',
        departmentCode: 'MNT',
        departmentName: 'Maintenance',
        level: 2,
        parentDepartmentId: 'DEP-0010',
        path: 'DEP-0010/DEP-0011',
        isActive: true
    },
    {
        departmentId: 'DEP-0012',
        tenantId: 'TNT-0001',
        plantId: 'PLNT-0001',
        departmentCode: 'UTIL',
        departmentName: 'Utilities',
        level: 2,
        parentDepartmentId: 'DEP-0010',
        path: 'DEP-0010/DEP-0012',
        isActive: true
    },
    {
        departmentId: 'DEP-0013',
        tenantId: 'TNT-0001',
        plantId: 'PLNT-0001',
        departmentCode: 'AUTO',
        departmentName: 'Automation / Instrumentation',
        level: 2,
        parentDepartmentId: 'DEP-0010',
        path: 'DEP-0010/DEP-0013',
        isActive: true
    },
    {
        departmentId: 'DEP-0014',
        tenantId: 'TNT-0001',
        plantId: 'PLNT-0001',
        departmentCode: 'DIGI',
        departmentName: 'Digital & Governance',
        level: 1,
        parentDepartmentId: null,
        path: 'DEP-0014',
        isActive: true
    },
    {
        departmentId: 'DEP-0015',
        tenantId: 'TNT-0001',
        plantId: 'PLNT-0001',
        departmentCode: 'IT',
        departmentName: 'Information Technology',
        level: 2,
        parentDepartmentId: 'DEP-0014',
        path: 'DEP-0014/DEP-0015',
        isActive: true
    },
    {
        departmentId: 'DEP-0016',
        tenantId: 'TNT-0001',
        plantId: 'PLNT-0001',
        departmentCode: 'MDM',
        departmentName: 'Master Data Management',
        level: 2,
        parentDepartmentId: 'DEP-0014',
        path: 'DEP-0014/DEP-0016',
        isActive: true
    }
], 'departmentId', { sequenceName: 'departmentId', prefix: 'DEP', padLength: 4 });

var allBlockDocs = [];
var allAreaDocs = [];
var allRoomDocs = [];

Object.keys(plantHierarchyConfig).forEach(function (plantId) {
    var plantConfig = plantHierarchyConfig[plantId] || {};
    (plantConfig.blocks || []).forEach(function (block) {
        allBlockDocs.push({
            blockId: block.blockId,
            tenantId: 'TNT-0001',
            plantId: plantId,
            blockCode: block.blockCode,
            blockName: block.blockName,
            displayOrder: block.displayOrder,
            isActive: true
        });
    });

    (plantConfig.areas || []).forEach(function (area) {
        allAreaDocs.push({
            areaId: area.areaId,
            tenantId: 'TNT-0001',
            plantId: plantId,
            blockId: area.blockId,
            areaCode: area.areaCode,
            areaName: area.areaName,
            displayOrder: area.displayOrder,
            isActive: true
        });
    });

    (plantConfig.rooms || []).forEach(function (room) {
        allRoomDocs.push({
            roomId: room.roomId,
            tenantId: 'TNT-0001',
            plantId: plantId,
            areaId: room.areaId,
            roomCode: room.roomCode,
            roomName: room.roomName,
            classification: room.classification,
            isActive: true
        });
    });
});

upsertMany('mdm_blocks', allBlockDocs, 'blockCode');
upsertMany('mdm_areas', allAreaDocs, 'areaCode');
upsertManyWithAutoId('mdm_rooms', allRoomDocs, 'roomId', { sequenceName: 'roomId', prefix: 'ROOM', padLength: 4 });

// ============================================
// Seed - SUPER_ADMIN
// ============================================

db.mdm_user_profiles.updateOne(
    { userId: 'SUPER_ADMIN' },
    {
        $set: {
            userTrackId: 'USR-0001',
            tenantId: 'TNT-0001',
            firstName: 'System',
            lastName: 'Administrator',
            phoneNumber: '+91-9000000001',
            title: 'Platform Super Administrator',
            userType: 'INTERNAL_EMPLOYEE',
            email: 'super_admin@adavis.com',
            empId: 'EMP-00001',
            isActive: true,
            isBlocked: false,
            isExternal: false,
            updatedAt: ISODate()
        },
        $setOnInsert: {
            createdAt: ISODate('2026-03-01T10:00:00Z')
        }
    },
    { upsert: true }
);

db.auth_users.updateOne(
    { userId: 'SUPER_ADMIN' },
    {
        $set: {
            username: 'super_admin',
            email: 'super_admin@adavis.com',
            status: 'ACTIVE',
            isLocked: false,
            failedAttempts: 0,
            updatedAt: ISODate()
        },
        $setOnInsert: {
            createdAt: ISODate('2026-03-01T10:00:00Z')
        }
    },
    { upsert: true }
);


// ============================================
// Seed - IT_ADMIN
// ============================================

db.mdm_user_profiles.updateOne(
    { userId: 'IT_ADMIN' },
    {
        $set: {
            userTrackId: 'USR-0002',
            tenantId: 'TNT-0001',
            firstName: 'IT',
            lastName: 'Administrator',
            phoneNumber: '+91-9000000002',
            title: 'IT Administrator',
            userType: 'INTERNAL_EMPLOYEE',
            email: 'it_admin@adavis.com',
            empId: 'EMP-00002',
            isActive: true,
            isBlocked: false,
            isExternal: false,
            updatedAt: ISODate()
        },
        $setOnInsert: {
            createdAt: ISODate('2026-03-01T10:00:00Z')
        }
    },
    { upsert: true }
);

db.auth_users.updateOne(
    { userId: 'IT_ADMIN' },
    {
        $set: {
            username: 'it_admin',
            email: 'it_admin@adavis.com',
            status: 'ACTIVE',
            isLocked: false,
            failedAttempts: 0,
            updatedAt: ISODate()
        },
        $setOnInsert: {
            createdAt: ISODate('2026-03-01T10:00:00Z')
        }
    },
    { upsert: true }
);


// ============================================
// Operational Users Seed
// ============================================

var operationalUsersSeed = [
    // --- PRODUCTION OPERATORS (PRODUCTION_OPERATOR_GROUP) ---
    {
        userId: 'PRODUCTION_OPERATOR_1',
        username: 'production_operator_1',
        email: 'production_operator_1@adavis.com',
        userTrackId: 'USR-0003',
        empId: 'EMP-00101',
        firstName: 'Production',
        lastName: 'Operator 1',
        phoneNumber: '+91-9876543210',
        title: 'Production Operator',
        groupId: 'GRP-0011'
    },
    {
        userId: 'PRODUCTION_OPERATOR_2',
        username: 'production_operator_2',
        email: 'production_operator_2@adavis.com',
        userTrackId: 'USR-0004',
        empId: 'EMP-00102',
        firstName: 'Production',
        lastName: 'Operator 2',
        phoneNumber: '+91-9876543212',
        title: 'Production Operator',
        groupId: 'GRP-0011'
    },
    {
        userId: 'PRODUCTION_OPERATOR_3',
        username: 'production_operator_3',
        email: 'production_operator_3@adavis.com',
        userTrackId: 'USR-0005',
        empId: 'EMP-00103',
        firstName: 'Production',
        lastName: 'Operator 3',
        phoneNumber: '+91-9876543214',
        title: 'Production Operator',
        groupId: 'GRP-0011'
    },

    // --- PRODUCTION REVIEWERS (PRODUCTION_REVIEWER_GROUP) ---
    {
        userId: 'PRODUCTION_REVIEWER_1',
        username: 'production_reviewer_1',
        email: 'production_reviewer_1@adavis.com',
        userTrackId: 'USR-0006',
        empId: 'EMP-00201',
        firstName: 'Production',
        lastName: 'Reviewer 1',
        phoneNumber: '+91-9876543213',
        title: 'Production Reviewer',
        groupId: 'GRP-0016'
    },
    {
        userId: 'PRODUCTION_REVIEWER_2',
        username: 'production_reviewer_2',
        email: 'production_reviewer_2@adavis.com',
        userTrackId: 'USR-0007',
        empId: 'EMP-00202',
        firstName: 'Production',
        lastName: 'Reviewer 2',
        phoneNumber: '+91-9876543216',
        title: 'Production Reviewer',
        groupId: 'GRP-0016'
    },
    {
        userId: 'PRODUCTION_REVIEWER_3',
        username: 'production_reviewer_3',
        email: 'production_reviewer_3@adavis.com',
        userTrackId: 'USR-0008',
        empId: 'EMP-00203',
        firstName: 'Production',
        lastName: 'Reviewer 3',
        phoneNumber: '+91-9876543217',
        title: 'Production Reviewer',
        groupId: 'GRP-0016'
    },

    // --- FINAL REVIEWERS (FINAL_REVIEWER_GROUP) ---
    {
        userId: 'FINAL_REVIEWER_1',
        username: 'final_reviewer_1',
        email: 'final_reviewer_1@adavis.com',
        userTrackId: 'USR-0009',
        empId: 'EMP-00301',
        firstName: 'Final',
        lastName: 'Reviewer 1',
        phoneNumber: '+91-9876543211',
        title: 'Final Reviewer',
        groupId: 'GRP-0017'
    },
    {
        userId: 'FINAL_REVIEWER_2',
        username: 'final_reviewer_2',
        email: 'final_reviewer_2@adavis.com',
        userTrackId: 'USR-0010',
        empId: 'EMP-00302',
        firstName: 'Final',
        lastName: 'Reviewer 2',
        phoneNumber: '+91-9876543219',
        title: 'Final Reviewer',
        groupId: 'GRP-0017'
    },
    {
        userId: 'FINAL_REVIEWER_3',
        username: 'final_reviewer_3',
        email: 'final_reviewer_3@adavis.com',
        userTrackId: 'USR-0011',
        empId: 'EMP-00303',
        firstName: 'Final',
        lastName: 'Reviewer 3',
        phoneNumber: '+91-9876543220',
        title: 'Final Reviewer',
        groupId: 'GRP-0017'
    }
];

operationalUsersSeed.forEach(function (u) {
    db.mdm_user_profiles.updateOne(
        { userId: u.userId },
        {
            $set: {
                userTrackId: u.userTrackId,
                tenantId: 'TNT-0001',
                firstName: u.firstName,
                lastName: u.lastName,
                phoneNumber: u.phoneNumber,
                title: u.title,
                userType: 'INTERNAL_EMPLOYEE',
                email: u.email,
                empId: u.empId,
                isActive: true,
                isBlocked: false,
                isExternal: false,
                updatedAt: ISODate()
            },
            $setOnInsert: {
                createdAt: ISODate('2026-03-01T10:00:00Z')
            }
        },
        { upsert: true }
    );

    db.auth_users.updateOne(
        { userId: u.userId },
        {
            $set: {
                username: u.username,
                email: u.email,
                status: 'ACTIVE',
                isLocked: false,
                failedAttempts: 0,
                updatedAt: ISODate()
            },
            $setOnInsert: {
                createdAt: ISODate('2026-03-01T10:00:00Z')
            }
        },
        { upsert: true }
    );

    db.mdm_user_auth_credentials.updateOne(
        { userId: u.userId },
        {
            $set: {
                email: u.email,
                passwordHash: DEFAULT_ADAVIS_PASSWORD_HASH,
                mustChangePassword: false,
                passwordUpdatedAt: ISODate(),
                updatedAt: ISODate()
            },
            $setOnInsert: {
                createdAt: ISODate('2026-03-01T10:05:00Z')
            }
        },
        { upsert: true }
    );
});

// ============================================
// Administrator Credentials (Password: Adavis@123)
// ============================================

db.mdm_user_auth_credentials.updateOne(
    { userId: 'SUPER_ADMIN' },
    {
        $set: {
            email: 'super_admin@adavis.com',
            passwordHash: DEFAULT_ADAVIS_PASSWORD_HASH,
            mustChangePassword: false,
            passwordUpdatedAt: ISODate(),
            updatedAt: ISODate()
        },
        $setOnInsert: {
            createdAt: ISODate('2026-03-01T10:05:00Z')
        }
    },
    { upsert: true }
);

db.mdm_user_auth_credentials.updateOne(
    { userId: 'IT_ADMIN' },
    {
        $set: {
            email: 'it_admin@adavis.com',
            passwordHash: DEFAULT_ADAVIS_PASSWORD_HASH,
            mustChangePassword: false,
            passwordUpdatedAt: ISODate(),
            updatedAt: ISODate()
        },
        $setOnInsert: {
            createdAt: ISODate('2026-03-01T10:05:00Z')
        }
    },
    { upsert: true }
);


var roleSeed = [
    {
        roleId: 'ROLE-0001',
        tenantId: 'TNT-0001',
        roleName: 'Platform Super Administrator',
        description: 'Platform Super Administrator',
        roleCode: 'SUPER_ADMIN',
        isActive: true,
        createdAt: ISODate('2026-01-20T10:30:00Z')
    },
    {
        roleId: 'ROLE-0002',
        tenantId: 'TNT-0001',
        roleName: 'IT Administrator',
        description: 'IT Administrator',
        roleCode: 'IT_ADMIN',
        isActive: true,
        createdAt: ISODate('2026-01-20T10:30:00Z')
    },
    {
        roleId: 'ROLE-0003',
        tenantId: 'TNT-0001',
        roleName: 'Plant Administrator',
        description: 'Plant Administrator',
        roleCode: 'PLANT_ADMIN',
        isActive: true,
        createdAt: ISODate('2026-01-20T10:30:00Z')
    },
    {
        roleId: 'ROLE-0004',
        tenantId: 'TNT-0001',
        roleName: 'Master Data Steward',
        description: 'Master Data Steward',
        roleCode: 'MASTER_DATA_STEWARD',
        isActive: true,
        createdAt: ISODate('2026-01-20T10:30:00Z')
    },
    {
        roleId: 'ROLE-0005',
        tenantId: 'TNT-0001',
        roleName: 'QA Manager',
        description: 'QA Manager',
        roleCode: 'QA_MANAGER',
        isActive: true,
        createdAt: ISODate('2026-01-20T10:30:00Z')
    },
    {
        roleId: 'ROLE-0006',
        tenantId: 'TNT-0001',
        roleName: 'QC Manager',
        description: 'QC Manager',
        roleCode: 'QC_MANAGER',
        isActive: true,
        createdAt: ISODate('2026-01-20T10:30:00Z')
    },
    {
        roleId: 'ROLE-0007',
        tenantId: 'TNT-0001',
        roleName: 'Compliance Officer',
        description: 'Compliance Officer',
        roleCode: 'COMPLIANCE_OFFICER',
        isActive: true,
        createdAt: ISODate('2026-01-20T10:30:00Z')
    },
    {
        roleId: 'ROLE-0008',
        tenantId: 'TNT-0001',
        roleName: 'Production Operator',
        description: 'Production Operator',
        roleCode: 'PRODUCTION_OPERATOR',
        isActive: true,
        createdAt: ISODate('2026-01-20T10:30:00Z')
    },
    {
        roleId: 'ROLE-0009',
        tenantId: 'TNT-0001',
        roleName: 'Shift Supervisor',
        description: 'Shift Supervisor',
        roleCode: 'SHIFT_SUPERVISOR',
        isActive: true,
        createdAt: ISODate('2026-01-20T10:30:00Z')
    },
    {
        roleId: 'ROLE-0010',
        tenantId: 'TNT-0001',
        roleName: 'Maintenance Technician',
        description: 'Maintenance Technician',
        roleCode: 'MAINTENANCE_TECHNICIAN',
        isActive: true,
        createdAt: ISODate('2026-01-20T10:30:00Z')
    },
    {
        roleId: 'ROLE-0011',
        tenantId: 'TNT-0001',
        roleName: 'Automation Engineer',
        description: 'Automation Engineer',
        roleCode: 'AUTOMATION_ENGINEER',
        isActive: true,
        createdAt: ISODate('2026-01-20T10:30:00Z')
    },
    {
        roleId: 'ROLE-0012',
        tenantId: 'TNT-0001',
        roleName: 'Utilities Engineer',
        description: 'Utilities Engineer',
        roleCode: 'UTILITIES_ENGINEER',
        isActive: true,
        createdAt: ISODate('2026-01-20T10:30:00Z')
    },
    {
        roleId: 'ROLE-0013',
        tenantId: 'TNT-0001',
        roleName: 'Supply Chain Manager',
        description: 'Supply Chain Manager',
        roleCode: 'SUPPLY_CHAIN_MANAGER',
        isActive: true,
        createdAt: ISODate('2026-01-20T10:30:00Z')
    },
    {
        roleId: 'ROLE-0014',
        tenantId: 'TNT-0001',
        roleName: 'Document Controller',
        description: 'Document Controller',
        roleCode: 'DOCUMENT_CONTROLLER',
        isActive: true,
        createdAt: ISODate('2026-01-20T10:30:00Z')
    },
    {
        roleId: 'ROLE-0015',
        tenantId: 'TNT-0001',
        roleName: 'IIOT Administrator',
        description: 'IIOT Administrator',
        roleCode: 'IIOT_ADMIN',
        isActive: true,
        createdAt: ISODate('2026-01-20T10:30:00Z')
    },
    {
        roleId: 'ROLE-0016',
        tenantId: 'TNT-0001',
        roleName: 'Production Reviewer',
        description: 'Production Reviewer',
        roleCode: 'PRODUCTION_REVIEWER',
        isActive: true,
        createdAt: ISODate('2026-01-20T10:30:00Z')
    },
    {
        roleId: 'ROLE-0017',
        tenantId: 'TNT-0001',
        roleName: 'Final Reviewer',
        description: 'Final Reviewer',
        roleCode: 'FINAL_REVIEWER',
        isActive: true,
        createdAt: ISODate('2026-01-20T10:30:00Z')
    }
];
upsertManyWithAutoId('mdm_roles', roleSeed, 'roleId', { sequenceName: 'roleId', prefix: 'ROLE', padLength: 4 });

var superAdminRole = db.mdm_roles.findOne({ tenantId: 'TNT-0001', roleCode: 'SUPER_ADMIN' });
var itAdminRole = db.mdm_roles.findOne({ tenantId: 'TNT-0001', roleCode: 'IT_ADMIN' });
var productionOperatorRole = db.mdm_roles.findOne({ tenantId: 'TNT-0001', roleCode: 'PRODUCTION_OPERATOR' });
var productionReviewerRole = db.mdm_roles.findOne({ tenantId: 'TNT-0001', roleCode: 'PRODUCTION_REVIEWER' });
var finalReviewerRole = db.mdm_roles.findOne({ tenantId: 'TNT-0001', roleCode: 'FINAL_REVIEWER' });
var shiftSupervisorRole = db.mdm_roles.findOne({ tenantId: 'TNT-0001', roleCode: 'SHIFT_SUPERVISOR' });

var superAdminRoleId = superAdminRole && superAdminRole.roleId ? superAdminRole.roleId : 'ROLE-0001';
var itAdminRoleId = itAdminRole && itAdminRole.roleId ? itAdminRole.roleId : 'ROLE-0002';
var productionOperatorRoleId = productionOperatorRole && productionOperatorRole.roleId ? productionOperatorRole.roleId : 'ROLE-0008';
var shiftSupervisorRoleId = shiftSupervisorRole && shiftSupervisorRole.roleId ? shiftSupervisorRole.roleId : 'ROLE-0009';
var productionReviewerRoleId = productionReviewerRole && productionReviewerRole.roleId ? productionReviewerRole.roleId : 'ROLE-0016';
var finalReviewerRoleId = finalReviewerRole && finalReviewerRole.roleId ? finalReviewerRole.roleId : 'ROLE-0017';

var groupSeed = [
    {
        groupId: 'GRP-0001',
        tenantId: 'TNT-0001',
        groupName: 'Platform Administrators',
        description: 'Platform Administrators',
        groupCode: 'PLATFORM_ADMIN',
        isActive: true,
        createdAt: ISODate('2026-01-20T11:00:00Z')
    },
    {
        groupId: 'GRP-0002',
        tenantId: 'TNT-0001',
        groupName: 'IT Administrators',
        description: 'IT Administrators',
        groupCode: 'IT_ADMIN',
        isActive: true,
        createdAt: ISODate('2026-01-20T11:00:00Z')
    },
    {
        groupId: 'GRP-0003',
        tenantId: 'TNT-0001',
        groupName: 'Plant Administration',
        description: 'Plant Administration',
        groupCode: 'PLANT_ADMIN',
        isActive: true,
        createdAt: ISODate('2026-01-20T11:00:00Z')
    },
    {
        groupId: 'GRP-0004',
        tenantId: 'TNT-0001',
        groupName: 'MDM Governance',
        description: 'MDM Governance',
        groupCode: 'MDM_GOVERNANCE',
        isActive: true,
        createdAt: ISODate('2026-01-20T11:00:00Z')
    },
    {
        groupId: 'GRP-0005',
        tenantId: 'TNT-0001',
        groupName: 'Quality and Compliance',
        description: 'Quality and Compliance',
        groupCode: 'QUALITY_COMPLIANCE',
        isActive: true,
        createdAt: ISODate('2026-01-20T11:00:00Z')
    },
    {
        groupId: 'GRP-0006',
        tenantId: 'TNT-0001',
        groupName: 'Production Operations',
        description: 'Production Operations',
        groupCode: 'PRODUCTION_OPERATIONS',
        isActive: true,
        createdAt: ISODate('2026-01-20T11:00:00Z')
    },
    {
        groupId: 'GRP-0007',
        tenantId: 'TNT-0001',
        groupName: 'Maintenance and Engineering',
        description: 'Maintenance and Engineering',
        groupCode: 'MAINTENANCE_ENGINEERING',
        isActive: true,
        createdAt: ISODate('2026-01-20T11:00:00Z')
    },
    {
        groupId: 'GRP-0008',
        tenantId: 'TNT-0001',
        groupName: 'Supply Chain Operations',
        description: 'Supply Chain Operations',
        groupCode: 'SUPPLY_CHAIN',
        isActive: true,
        createdAt: ISODate('2026-01-20T11:00:00Z')
    },
    {
        groupId: 'GRP-0009',
        tenantId: 'TNT-0001',
        groupName: 'Document Control',
        description: 'Document Control',
        groupCode: 'DOCUMENT_CONTROL',
        isActive: true,
        createdAt: ISODate('2026-01-20T11:00:00Z')
    },
    {
        groupId: 'GRP-0010',
        tenantId: 'TNT-0001',
        groupName: 'IIOT Operations',
        description: 'IIOT Operations',
        groupCode: 'IIOT_OPERATIONS',
        isActive: true,
        createdAt: ISODate('2026-01-20T11:00:00Z')
    },
    {
        groupId: 'GRP-0011',
        tenantId: 'TNT-0001',
        groupName: 'Production Operator Group',
        description: 'Production Operator Group',
        groupCode: 'PRODUCTION_OPERATOR_GROUP',
        isActive: true,
        createdAt: ISODate('2026-01-20T11:00:00Z')
    },
    {
        groupId: 'GRP-0012',
        tenantId: 'TNT-0001',
        groupName: 'Shift Supervisors',
        description: 'Shift Supervisors',
        groupCode: 'SHIFT_SUPERVISOR',
        isActive: true,
        createdAt: ISODate('2026-01-20T11:00:00Z')
    },
    {
        groupId: 'GRP-0016',
        tenantId: 'TNT-0001',
        groupName: 'Production Reviewer Group',
        description: 'Production Reviewer Group',
        groupCode: 'PRODUCTION_REVIEWER_GROUP',
        isActive: true,
        createdAt: ISODate('2026-01-20T11:00:00Z')
    },
    {
        groupId: 'GRP-0017',
        tenantId: 'TNT-0001',
        groupName: 'Final Reviewer Group',
        description: 'Final Reviewer Group',
        groupCode: 'FINAL_REVIEWER_GROUP',
        isActive: true,
        createdAt: ISODate('2026-01-20T11:00:00Z')
    }
];
upsertManyWithAutoId('mdm_user_groups', groupSeed, 'groupId', { sequenceName: 'groupId', prefix: 'GRP', padLength: 4 });

var platformAdminGroup = db.mdm_user_groups.findOne({ tenantId: 'TNT-0001', groupCode: 'PLATFORM_ADMIN' });
var itAdminGroup = db.mdm_user_groups.findOne({ tenantId: 'TNT-0001', groupCode: 'IT_ADMIN' });
var productionOperatorGroup = db.mdm_user_groups.findOne({ tenantId: 'TNT-0001', groupCode: 'PRODUCTION_OPERATOR_GROUP' });
var productionReviewerGroup = db.mdm_user_groups.findOne({ tenantId: 'TNT-0001', groupCode: 'PRODUCTION_REVIEWER_GROUP' });
var finalReviewerGroup = db.mdm_user_groups.findOne({ tenantId: 'TNT-0001', groupCode: 'FINAL_REVIEWER_GROUP' });
var shiftSupervisorGroup = db.mdm_user_groups.findOne({ tenantId: 'TNT-0001', groupCode: 'SHIFT_SUPERVISOR' });

var platformAdminGroupId = platformAdminGroup && platformAdminGroup.groupId ? platformAdminGroup.groupId : 'GRP-0001';
var itAdminGroupId = itAdminGroup && itAdminGroup.groupId ? itAdminGroup.groupId : 'GRP-0002';
var productionOperatorGroupId = productionOperatorGroup && productionOperatorGroup.groupId ? productionOperatorGroup.groupId : 'GRP-0011';
var shiftSupervisorGroupId = shiftSupervisorGroup && shiftSupervisorGroup.groupId ? shiftSupervisorGroup.groupId : 'GRP-0012';
var productionReviewerGroupId = productionReviewerGroup && productionReviewerGroup.groupId ? productionReviewerGroup.groupId : 'GRP-0016';
var finalReviewerGroupId = finalReviewerGroup && finalReviewerGroup.groupId ? finalReviewerGroup.groupId : 'GRP-0017';

var moduleSeed = [
    { moduleId: 'MOD-0001', moduleCode: 'MOD-MDM', moduleName: 'Master Data Management', displayOrder: 1, isActive: true },
    { moduleId: 'MOD-0002', moduleCode: 'MOD-IIOT', moduleName: 'IIOT Data Management', displayOrder: 2, isActive: true },
    { moduleId: 'MOD-0003', moduleCode: 'MOD-DMS', moduleName: 'Data Management System', displayOrder: 3, isActive: true }
];
upsertManyWithAutoId('mdm_modules', moduleSeed, 'moduleId', { sequenceName: 'moduleId', prefix: 'MOD', padLength: 4 });

var screenSeed = [
    { screenId: 'SCR-0001', moduleId: 'MOD-0001', moduleCode: 'MOD-MDM', screenCode: 'SCR-MDM-DASHBOARD', screenName: 'Dashboard', displayOrder: 1, isActive: true },
    { screenId: 'SCR-0002', moduleId: 'MOD-0001', moduleCode: 'MOD-MDM', screenCode: 'SCR-MDM-TENANT-LICENSE', screenName: 'Tenant & License Governance', displayOrder: 2, isActive: true },
    { screenId: 'SCR-0003', moduleId: 'MOD-0001', moduleCode: 'MOD-MDM', screenCode: 'SCR-MDM-PLANT-TOPOLOGY', screenName: 'Plant Topology', displayOrder: 3, isActive: true },
    { screenId: 'SCR-0004', moduleId: 'MOD-0001', moduleCode: 'MOD-MDM', screenCode: 'SCR-MDM-DEPARTMENT', screenName: 'Department', displayOrder: 4, isActive: true },
    { screenId: 'SCR-0005', moduleId: 'MOD-0001', moduleCode: 'MOD-MDM', screenCode: 'SCR-MDM-USER-ROLE-GROUPS', screenName: 'User, Role & Access Management', displayOrder: 5, isActive: true },
    { screenId: 'SCR-0006', moduleId: 'MOD-0001', moduleCode: 'MOD-MDM', screenCode: 'SCR-MDM-IIOT-MASTER', screenName: 'Equipment & Critical Parameter Master Data', displayOrder: 6, isActive: true },
    { screenId: 'SCR-0007', moduleId: 'MOD-0001', moduleCode: 'MOD-MDM', screenCode: 'SCR-MDM-AUDIT-REPORTING', screenName: 'Audit & Reporting', displayOrder: 7, isActive: true },
    { screenId: 'SCR-0008', moduleId: 'MOD-0002', moduleCode: 'MOD-IIOT', screenCode: 'SCR-IIOT-EQUIPMENT-OVERVIEW', screenName: 'Equipment Overview', displayOrder: 1, isActive: true },
    { screenId: 'SCR-0009', moduleId: 'MOD-0002', moduleCode: 'MOD-IIOT', screenCode: 'SCR-IIOT-MONITORING-CONSOLE', screenName: 'Monitoring Console', displayOrder: 2, isActive: true },
    { screenId: 'SCR-0010', moduleId: 'MOD-0002', moduleCode: 'MOD-IIOT', screenCode: 'SCR-IIOT-ANALYTICS-OEE', screenName: 'Analytics OEE', displayOrder: 3, isActive: true },
    { screenId: 'SCR-0011', moduleId: 'MOD-0002', moduleCode: 'MOD-IIOT', screenCode: 'SCR-IIOT-PENDING-BATCHES', screenName: 'Pending Batches', displayOrder: 4, isActive: true },
    { screenId: 'SCR-0012', moduleId: 'MOD-0002', moduleCode: 'MOD-IIOT', screenCode: 'SCR-IIOT-APPROVED-BATCHES', screenName: 'Approved Batches', displayOrder: 5, isActive: true },
    { screenId: 'SCR-0013', moduleId: 'MOD-0001', moduleCode: 'MOD-MDM', screenCode: 'SCR-MDM-PRINT-MANAGEMENT', screenName: 'Print Management', displayOrder: 8, isActive: true }
];
upsertManyWithAutoId('mdm_screens', screenSeed, 'screenId', { sequenceName: 'screenId', prefix: 'SCR', padLength: 4 });

var featureSeed = [
    { featureId: 'FEAT-0001', moduleId: 'MOD-0001', moduleCode: 'MOD-MDM', screenId: 'SCR-0001', screenCode: 'SCR-MDM-DASHBOARD', featureCode: 'FEAT-MDM-DASHBOARD-OVERVIEW', featureName: 'Overview', displayOrder: 1, isActive: true },
    { featureId: 'FEAT-0002', moduleId: 'MOD-0001', moduleCode: 'MOD-MDM', screenId: 'SCR-0002', screenCode: 'SCR-MDM-TENANT-LICENSE', featureCode: 'FEAT-MDM-MANAGE-TENANT', featureName: 'Manage Tenant', displayOrder: 1, isActive: true },
    { featureId: 'FEAT-0003', moduleId: 'MOD-0001', moduleCode: 'MOD-MDM', screenId: 'SCR-0002', screenCode: 'SCR-MDM-TENANT-LICENSE', featureCode: 'FEAT-MDM-MANAGE-LICENSE', featureName: 'Manage License', displayOrder: 2, isActive: true },
    { featureId: 'FEAT-0004', moduleId: 'MOD-0001', moduleCode: 'MOD-MDM', screenId: 'SCR-0003', screenCode: 'SCR-MDM-PLANT-TOPOLOGY', featureCode: 'FEAT-MDM-MANAGE-PLANTS', featureName: 'Manage Plants', displayOrder: 1, isActive: true },
    { featureId: 'FEAT-0005', moduleId: 'MOD-0001', moduleCode: 'MOD-MDM', screenId: 'SCR-0003', screenCode: 'SCR-MDM-PLANT-TOPOLOGY', featureCode: 'FEAT-MDM-MANAGE-BUILDINGS', featureName: 'Manage Buildings', displayOrder: 2, isActive: true },
    { featureId: 'FEAT-0006', moduleId: 'MOD-0001', moduleCode: 'MOD-MDM', screenId: 'SCR-0003', screenCode: 'SCR-MDM-PLANT-TOPOLOGY', featureCode: 'FEAT-MDM-MANAGE-AREAS', featureName: 'Manage Areas', displayOrder: 3, isActive: true },
    { featureId: 'FEAT-0007', moduleId: 'MOD-0001', moduleCode: 'MOD-MDM', screenId: 'SCR-0003', screenCode: 'SCR-MDM-PLANT-TOPOLOGY', featureCode: 'FEAT-MDM-MANAGE-ROOMS', featureName: 'Manage Rooms', displayOrder: 4, isActive: true },
    { featureId: 'FEAT-0008', moduleId: 'MOD-0001', moduleCode: 'MOD-MDM', screenId: 'SCR-0004', screenCode: 'SCR-MDM-DEPARTMENT', featureCode: 'FEAT-MDM-MANAGE-DEPARTMENTS', featureName: 'Manage Departments', displayOrder: 1, isActive: true },
    { featureId: 'FEAT-0009', moduleId: 'MOD-0001', moduleCode: 'MOD-MDM', screenId: 'SCR-0005', screenCode: 'SCR-MDM-USER-ROLE-GROUPS', featureCode: 'FEAT-MDM-MANAGE-USERS', featureName: 'Manage Users', displayOrder: 1, isActive: true },
    { featureId: 'FEAT-0010', moduleId: 'MOD-0001', moduleCode: 'MOD-MDM', screenId: 'SCR-0005', screenCode: 'SCR-MDM-USER-ROLE-GROUPS', featureCode: 'FEAT-MDM-MANAGE-ROLES', featureName: 'Manage Roles', displayOrder: 2, isActive: true },
    { featureId: 'FEAT-0011', moduleId: 'MOD-0001', moduleCode: 'MOD-MDM', screenId: 'SCR-0005', screenCode: 'SCR-MDM-USER-ROLE-GROUPS', featureCode: 'FEAT-MDM-MANAGE-ROLE-PERMISSIONS', featureName: 'Manage Role Permissions', displayOrder: 3, isActive: true },
    { featureId: 'FEAT-0012', moduleId: 'MOD-0001', moduleCode: 'MOD-MDM', screenId: 'SCR-0005', screenCode: 'SCR-MDM-USER-ROLE-GROUPS', featureCode: 'FEAT-MDM-TAG-USERS-TO-PLANTS-AND-ROLES', featureName: 'Tag Users to Plants & Roles', displayOrder: 4, isActive: true },
    { featureId: 'FEAT-0014', moduleId: 'MOD-0001', moduleCode: 'MOD-MDM', screenId: 'SCR-0006', screenCode: 'SCR-MDM-IIOT-MASTER', featureCode: 'FEAT-MDM-MANAGE-EQUIPMENT', featureName: 'Manage Equipment', displayOrder: 1, isActive: true },
    { featureId: 'FEAT-0015', moduleId: 'MOD-0001', moduleCode: 'MOD-MDM', screenId: 'SCR-0006', screenCode: 'SCR-MDM-IIOT-MASTER', featureCode: 'FEAT-MDM-MANAGE-EQUIPMENT-CRITICAL-PARAMETERS', featureName: 'Manage Equipment Critical Parameters', displayOrder: 2, isActive: true },
    { featureId: 'FEAT-0016', moduleId: 'MOD-0001', moduleCode: 'MOD-MDM', screenId: 'SCR-0006', screenCode: 'SCR-MDM-IIOT-MASTER', featureCode: 'FEAT-MDM-MANAGE-EQUIPMENT-CRITICAL-PARAMETER-LIMITS', featureName: 'Manage Equipment Critical Parameter Limits', displayOrder: 3, isActive: true },
    { featureId: 'FEAT-0017', moduleId: 'MOD-0001', moduleCode: 'MOD-MDM', screenId: 'SCR-0007', screenCode: 'SCR-MDM-AUDIT-REPORTING', featureCode: 'FEAT-MDM-AUDIT-LOGS', featureName: 'Audit Logs', displayOrder: 1, isActive: true },
    { featureId: 'FEAT-0018', moduleId: 'MOD-0001', moduleCode: 'MOD-MDM', screenId: 'SCR-0007', screenCode: 'SCR-MDM-AUDIT-REPORTING', featureCode: 'FEAT-MDM-REPORTS', featureName: 'Reports', displayOrder: 2, isActive: true },
    { featureId: 'FEAT-0019', moduleId: 'MOD-0002', moduleCode: 'MOD-IIOT', screenId: 'SCR-0008', screenCode: 'SCR-IIOT-EQUIPMENT-OVERVIEW', featureCode: 'FEAT-IIOT-EQUIPMENT-HEALTH-STATUS-PERFORMANCE-TREND', featureName: 'Equipment Health, Status & Performance Trend', displayOrder: 1, isActive: true },
    { featureId: 'FEAT-0020', moduleId: 'MOD-0002', moduleCode: 'MOD-IIOT', screenId: 'SCR-0009', screenCode: 'SCR-IIOT-MONITORING-CONSOLE', featureCode: 'FEAT-IIOT-EQUIPMENT-MONITORING', featureName: 'Equipment Monitoring', displayOrder: 1, isActive: true },
    { featureId: 'FEAT-0021', moduleId: 'MOD-0002', moduleCode: 'MOD-IIOT', screenId: 'SCR-0010', screenCode: 'SCR-IIOT-ANALYTICS-OEE', featureCode: 'FEAT-IIOT-OVERALL-EQUIPMENT-EFFICIENCY', featureName: 'Overall Equipment Efficiency', displayOrder: 1, isActive: true },
    { featureId: 'FEAT-0022', moduleId: 'MOD-0002', moduleCode: 'MOD-IIOT', screenId: 'SCR-0011', screenCode: 'SCR-IIOT-PENDING-BATCHES', featureCode: 'FEAT-IIOT-SEND-BATCH-FOR-APPROVAL', featureName: 'Send Batch For Approval', displayOrder: 1, isActive: true },
    { featureId: 'FEAT-0023', moduleId: 'MOD-0002', moduleCode: 'MOD-IIOT', screenId: 'SCR-0012', screenCode: 'SCR-IIOT-APPROVED-BATCHES', featureCode: 'FEAT-IIOT-APPROVE-OR-REJECT-BATCH', featureName: 'Approve or Reject Batch', displayOrder: 1, isActive: true },
    { featureId: 'FEAT-0024', moduleId: 'MOD-0001', moduleCode: 'MOD-MDM', screenId: 'SCR-0013', screenCode: 'SCR-MDM-PRINT-MANAGEMENT', featureCode: 'FEAT-MDM-PRINT-PERMISSIONS', featureName: 'Manage Print Permissions', displayOrder: 1, isActive: true },
    { featureId: 'FEAT-0025', moduleId: 'MOD-0001', moduleCode: 'MOD-MDM', screenId: 'SCR-0013', screenCode: 'SCR-MDM-PRINT-MANAGEMENT', featureCode: 'FEAT-MDM-PRINT-AUDIT', featureName: 'Print Audit Trail', displayOrder: 2, isActive: true }
];
upsertManyWithAutoId('mdm_features', featureSeed, 'featureId', { sequenceName: 'featureId', prefix: 'FEAT', padLength: 4 });

upsertMany('mdm_role_assignments_to_user_groups', [
    { groupId: 'GRP-0001', roleId: 'ROLE-0001', isActive: true, assignedAt: ISODate('2026-03-01T10:10:00Z'), assignedBy: 'SYSTEM' },
    { groupId: 'GRP-0002', roleId: 'ROLE-0002', isActive: true, assignedAt: ISODate('2026-03-01T10:10:00Z'), assignedBy: 'SYSTEM' },
    { groupId: 'GRP-0003', roleId: 'ROLE-0003', isActive: true, assignedAt: ISODate('2026-03-01T10:10:00Z'), assignedBy: 'SYSTEM' },
    { groupId: 'GRP-0004', roleId: 'ROLE-0004', isActive: true, assignedAt: ISODate('2026-03-01T10:10:00Z'), assignedBy: 'SYSTEM' },
    { groupId: 'GRP-0005', roleId: 'ROLE-0005', isActive: true, assignedAt: ISODate('2026-03-01T10:10:00Z'), assignedBy: 'SYSTEM' },
    { groupId: 'GRP-0005', roleId: 'ROLE-0006', isActive: true, assignedAt: ISODate('2026-03-01T10:10:00Z'), assignedBy: 'SYSTEM' },
    { groupId: 'GRP-0005', roleId: 'ROLE-0007', isActive: true, assignedAt: ISODate('2026-03-01T10:10:00Z'), assignedBy: 'SYSTEM' },
    { groupId: 'GRP-0006', roleId: 'ROLE-0008', isActive: true, assignedAt: ISODate('2026-03-01T10:10:00Z'), assignedBy: 'SYSTEM' },
    { groupId: 'GRP-0006', roleId: 'ROLE-0009', isActive: true, assignedAt: ISODate('2026-03-01T10:10:00Z'), assignedBy: 'SYSTEM' },
    { groupId: 'GRP-0007', roleId: 'ROLE-0010', isActive: true, assignedAt: ISODate('2026-03-01T10:10:00Z'), assignedBy: 'SYSTEM' },
    { groupId: 'GRP-0007', roleId: 'ROLE-0011', isActive: true, assignedAt: ISODate('2026-03-01T10:10:00Z'), assignedBy: 'SYSTEM' },
    { groupId: 'GRP-0007', roleId: 'ROLE-0012', isActive: true, assignedAt: ISODate('2026-03-01T10:10:00Z'), assignedBy: 'SYSTEM' },
    { groupId: 'GRP-0008', roleId: 'ROLE-0013', isActive: true, assignedAt: ISODate('2026-03-01T10:10:00Z'), assignedBy: 'SYSTEM' },
    { groupId: 'GRP-0009', roleId: 'ROLE-0014', isActive: true, assignedAt: ISODate('2026-03-01T10:10:00Z'), assignedBy: 'SYSTEM' },
    { groupId: 'GRP-0010', roleId: 'ROLE-0015', isActive: true, assignedAt: ISODate('2026-03-01T10:10:00Z'), assignedBy: 'SYSTEM' },
    { groupId: 'GRP-0011', roleId: 'ROLE-0008', isActive: true, assignedAt: ISODate('2026-03-01T10:10:00Z'), assignedBy: 'SYSTEM' },
    { groupId: 'GRP-0012', roleId: 'ROLE-0009', isActive: true, assignedAt: ISODate('2026-03-01T10:10:00Z'), assignedBy: 'SYSTEM' },
    { groupId: 'GRP-0016', roleId: 'ROLE-0016', isActive: true, assignedAt: ISODate('2026-03-01T10:10:00Z'), assignedBy: 'SYSTEM' },
    { groupId: 'GRP-0017', roleId: 'ROLE-0017', isActive: true, assignedAt: ISODate('2026-03-01T10:10:00Z'), assignedBy: 'SYSTEM' }
], 'roleId');

upsertOne('mdm_user_assignments_to_user_groups', { userId: 'SUPER_ADMIN', groupId: 'GRP-0001' }, {
    userId: 'SUPER_ADMIN',
    groupId: 'GRP-0001',
    isActive: true,
    assignedAt: ISODate('2026-03-01T10:10:00Z'),
    assignedBy: 'SYSTEM'
});

upsertOne('mdm_user_assignments_to_user_groups', { userId: 'IT_ADMIN', groupId: 'GRP-0002' }, {
    userId: 'IT_ADMIN',
    groupId: 'GRP-0002',
    isActive: true,
    assignedAt: ISODate('2026-03-01T10:10:00Z'),
    assignedBy: 'SYSTEM'
});

upsertOne('mdm_user_context_assignments', { assignmentId: 'ASGN-000001' }, {
    assignmentId: 'ASGN-000001',
    tenantId: 'TNT-0001',
    userId: 'SUPER_ADMIN',
    plantId: 'PLNT-0001',
    departmentId: 'DEP-0001',
    groupId: 'GRP-0001',
    isActive: true
});

upsertOne('mdm_user_context_assignments', { assignmentId: 'ASGN-000002' }, {
    assignmentId: 'ASGN-000002',
    tenantId: 'TNT-0001',
    userId: 'IT_ADMIN',
    plantId: 'PLNT-0001',
    departmentId: 'DEP-0001',
    groupId: 'GRP-0002',
    isActive: true
});

operationalUsersSeed.forEach(function (u, idx) {
    var assignedGroupId = u.groupId;
    upsertOne('mdm_user_assignments_to_user_groups', { userId: u.userId, groupId: assignedGroupId }, {
        userId: u.userId,
        groupId: assignedGroupId,
        isActive: true,
        assignedAt: ISODate('2026-03-01T10:10:00Z'),
        assignedBy: 'SYSTEM'
    });

    var asgnId = toPaddedId('ASGN', idx + 7, 6);
    upsertOne('mdm_user_context_assignments', { assignmentId: asgnId }, {
        assignmentId: asgnId,
        tenantId: 'TNT-0001',
        userId: u.userId,
        plantId: 'PLNT-0001',
        departmentId: 'DEP-0002',
        groupId: assignedGroupId,
        isActive: true
    });
});

upsertOne('mdm_role_permissions', { roleId: superAdminRoleId, moduleId: 'MOD-0001', version: 1 },
    buildRolePermissionDocument('TNT-0001', superAdminRoleId, 'MOD-0001', screenSeed, featureSeed)
);

upsertOne('mdm_role_permissions', { roleId: superAdminRoleId, moduleId: 'MOD-0002', version: 1 },
    buildRolePermissionDocument('TNT-0001', superAdminRoleId, 'MOD-0002', screenSeed, featureSeed)
);

upsertOne('mdm_role_permissions', { roleId: superAdminRoleId, moduleId: 'MOD-0003', version: 1 },
    buildRolePermissionDocument('TNT-0001', superAdminRoleId, 'MOD-0003', screenSeed, featureSeed)
);

upsertOne('mdm_role_permissions', { roleId: itAdminRoleId, moduleId: 'MOD-0001', version: 1 },
    buildRolePermissionDocument('TNT-0001', itAdminRoleId, 'MOD-0001', screenSeed, featureSeed)
);

upsertOne('mdm_role_permissions', { roleId: itAdminRoleId, moduleId: 'MOD-0002', version: 1 },
    buildRolePermissionDocument('TNT-0001', itAdminRoleId, 'MOD-0002', screenSeed, featureSeed)
);

upsertOne('mdm_role_permissions', { roleId: productionOperatorRoleId, moduleId: 'MOD-0002', version: 1 }, {
    tenantId: 'TNT-0001',
    roleId: productionOperatorRoleId,
    moduleId: 'MOD-0002',
    version: 1,
    isActive: true,
    effectiveFrom: ISODate('2026-03-01T00:00:00Z'),
    effectiveTo: null,
    screenPermissions: [
        {
            screenId: 'SCR-0008',
            actions: ['READ'],
            featurePermissions: []
        },
        {
            screenId: 'SCR-0009',
            actions: ['READ'],
            featurePermissions: []
        },
        {
            screenId: 'SCR-0010',
            actions: ['READ'],
            featurePermissions: []
        },
        {
            screenId: 'SCR-0011',
            actions: ['READ', 'WRITE', 'REVIEW'],
            featurePermissions: [
                {
                    featureId: 'FEAT-0022',
                    actions: ['READ', 'WRITE', 'REVIEW']
                }
            ]
        },
        {
            screenId: 'SCR-0012',
            actions: ['READ'],
            featurePermissions: []
        }
    ]
});

upsertOne('mdm_role_permissions', { roleId: productionReviewerRoleId, moduleId: 'MOD-0002', version: 1 }, {
    tenantId: 'TNT-0001',
    roleId: productionReviewerRoleId,
    moduleId: 'MOD-0002',
    version: 1,
    isActive: true,
    effectiveFrom: ISODate('2026-03-01T00:00:00Z'),
    effectiveTo: null,
    screenPermissions: [
        {
            screenId: 'SCR-0008',
            actions: ['READ'],
            featurePermissions: []
        },
        {
            screenId: 'SCR-0009',
            actions: ['READ'],
            featurePermissions: []
        },
        {
            screenId: 'SCR-0010',
            actions: ['READ'],
            featurePermissions: []
        },
        {
            screenId: 'SCR-0011',
            actions: ['READ', 'REVIEW'],
            featurePermissions: [
                {
                    featureId: 'FEAT-0022',
                    actions: ['READ', 'REVIEW']
                }
            ]
        },
        {
            screenId: 'SCR-0012',
            actions: ['READ', 'REVIEW'],
            featurePermissions: [
                {
                    featureId: 'FEAT-0023',
                    actions: ['READ', 'REVIEW']
                }
            ]
        }
    ]
});

upsertOne('mdm_role_permissions', { roleId: finalReviewerRoleId, moduleId: 'MOD-0002', version: 1 }, {
    tenantId: 'TNT-0001',
    roleId: finalReviewerRoleId,
    moduleId: 'MOD-0002',
    version: 1,
    isActive: true,
    effectiveFrom: ISODate('2026-03-01T00:00:00Z'),
    effectiveTo: null,
    screenPermissions: [
        {
            screenId: 'SCR-0008',
            actions: ['READ'],
            featurePermissions: []
        },
        {
            screenId: 'SCR-0009',
            actions: ['READ'],
            featurePermissions: []
        },
        {
            screenId: 'SCR-0010',
            actions: ['READ'],
            featurePermissions: []
        },
        {
            screenId: 'SCR-0011',
            actions: ['READ', 'REVIEW'],
            featurePermissions: [
                {
                    featureId: 'FEAT-0022',
                    actions: ['READ', 'REVIEW']
                }
            ]
        },
        {
            screenId: 'SCR-0012',
            actions: ['READ', 'REVIEW', 'APPROVE'],
            featurePermissions: [
                {
                    featureId: 'FEAT-0023',
                    actions: ['READ', 'REVIEW', 'APPROVE']
                }
            ]
        }
    ]
});

upsertOne('mdm_role_permissions', { roleId: shiftSupervisorRoleId, moduleId: 'MOD-0002', version: 1 }, {
    tenantId: 'TNT-0001',
    roleId: shiftSupervisorRoleId,
    moduleId: 'MOD-0002',
    version: 1,
    isActive: true,
    effectiveFrom: ISODate('2026-03-01T00:00:00Z'),
    effectiveTo: null,
    screenPermissions: [
        {
            screenId: 'SCR-0008',
            actions: ['READ'],
            featurePermissions: []
        },
        {
            screenId: 'SCR-0009',
            actions: ['READ'],
            featurePermissions: []
        },
        {
            screenId: 'SCR-0010',
            actions: ['READ'],
            featurePermissions: []
        },
        {
            screenId: 'SCR-0011',
            actions: ['READ', 'REVIEW'],
            featurePermissions: [
                {
                    featureId: 'FEAT-0022',
                    actions: ['READ', 'REVIEW']
                }
            ]
        },
        {
            screenId: 'SCR-0012',
            actions: ['READ', 'REVIEW', 'APPROVE'],
            featurePermissions: [
                {
                    featureId: 'FEAT-0023',
                    actions: ['READ', 'REVIEW', 'APPROVE']
                }
            ]
        }
    ]
});


upsertOne('mdm_licenses', { tenantId: 'TNT-0001' }, {
    tenantId: 'TNT-0001',
    licenseKey: 'LIC-ADAVIS-TNT-0001-2026',
    plan: {
        planId: 'PLAN_ENTERPRISE',
        planName: 'Enterprise',
        planType: 'PAID'
    },
    modules: ['MOD-MDM', 'MOD-IIOT'],
    maxUsers: 500,
    currentUsers: 6,
    status: 'ACTIVE',
    metadata: {
        tenantId: 'TNT-0001',
        tokenIssuer: 'ADAVIS',
        version: 1
    },
    startDate: now(),
    expiryDate: new Date(now().getTime() + 365 * 24 * 60 * 60 * 1000),
    encryptedLicenseToken: 'eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCJ9.eyJ0ZW5hbnRJZCI6IlROVC0wMDA0IiwibGljZW5jZUtleSI6IkxJQy0wMDAxIiwicGxhbiI6eyJwbGFuSWQiOiJQTEFOX0VOVEVSUFJJU0UiLCJwbGFuTmFtZSI6IkVudGVycHJpc2UiLCJwbGFuVHlwZSI6IlBBSUQifSwibW9kdWxlcyI6WyJNRE0iLCJJSU9UIl0sIm1heFVzZXJzIjo1MDAsInN0YXJ0RGF0ZSI6IjIwMjYtMDctMDEiLCJleHBpcnlEYXRlIjoiMjAyNy0wOS0zMCIsInZlcnNpb24iOjEsImlzcyI6IkFEQVZJUyIsImlhdCI6MTc4NTUxODM2OCwiZXhwIjoxODE3MDU0MzY4fQ.DX3oEbyCa2_yVINBy5wE4vIv6-QpXRDeSTGgd_xSv40C_d9TktTRT6C5KCSuuuQQ1IqO2k7A-onq2CIqQv0wir0bkz7g1AQxTODAeltaxelDDhJCoQ-fUDcldIRAPivgeDN2I93k909lpbjSTQFVs66yB8_olcWMRZWZLf31bVkaO424BzBUAzZzATGo3c3Bhu4X0zT2nwGNidY1YriojXNsH47CnCg1DJusu7NLDd_iD2fjKXm6HpWdfCTPL9b9dKsNkGSGjsaDAZtfjCwh8u9aCLob83EN9LXCet6NhEZF4713D1a6mBseS7fJ6RVD0pWTycOWEcNoYNKx9BxQgg',
    isDeleted: false
});

logInfo('Initializing auto-increment ID sequences...');

var sequenceDefinitions = [
    { sequenceName: 'tenantId', collectionName: 'mdm_tenants', fieldName: 'tenantId', prefix: 'TNT', padLength: 4, seedValues: ['TNT-0001'] },
    { sequenceName: 'plantId', collectionName: 'mdm_plants', fieldName: 'plantId', prefix: 'PLNT', padLength: 4, seedValues: ['PLNT-0001', 'PLNT-0002'] },
    { sequenceName: 'blockId', collectionName: 'mdm_blocks', fieldName: 'blockId', prefix: 'BLK', padLength: 4, seedValues: ['BLK-0001', 'BLK-0002', 'BLK-0003', 'BLK-0004'] },
    { sequenceName: 'areaId', collectionName: 'mdm_areas', fieldName: 'areaId', prefix: 'AREA', padLength: 4, seedValues: ['AREA-0001', 'AREA-0002', 'AREA-0003', 'AREA-0004', 'AREA-0005', 'AREA-0006', 'AREA-0007', 'AREA-0008', 'AREA-0009', 'AREA-0010', 'AREA-0011'] },
    { sequenceName: 'departmentId', collectionName: 'mdm_departments', fieldName: 'departmentId', prefix: 'DEP', padLength: 4, seedValues: ['DEP-0001', 'DEP-0002', 'DEP-0003', 'DEP-0004', 'DEP-0005', 'DEP-0006', 'DEP-0007', 'DEP-0008', 'DEP-0009', 'DEP-0010', 'DEP-0011', 'DEP-0012', 'DEP-0013', 'DEP-0014', 'DEP-0015', 'DEP-0016'] },
    { sequenceName: 'roomId', collectionName: 'mdm_rooms', fieldName: 'roomId', prefix: 'ROOM', padLength: 4, seedValues: ['ROOM-0001', 'ROOM-0002', 'ROOM-0003', 'ROOM-0004', 'ROOM-0005', 'ROOM-0006', 'ROOM-0007', 'ROOM-0008', 'ROOM-0009', 'ROOM-0010', 'ROOM-0011', 'ROOM-0012', 'ROOM-0013', 'ROOM-0014', 'ROOM-0015', 'ROOM-0016', 'ROOM-0017'] },
    { sequenceName: 'userTrackId', collectionName: 'mdm_user_profiles', fieldName: 'userTrackId', prefix: 'USR', padLength: 4, seedValues: ['USR-0001', 'USR-0002', 'USR-0003', 'USR-0004', 'USR-0005', 'USR-0006', 'USR-0007', 'USR-0008', 'USR-0010', 'USR-0011', 'USR-0016', 'USR-0021', 'USR-0022', 'USR-0023', 'USR-0024', 'USR-0025', 'USR-0026', 'USR-0027', 'USR-0028', 'USR-0029', 'USR-0030', 'USR-0031', 'USR-0032', 'USR-0033', 'USR-0034', 'USR-0035', 'USR-0036', 'USR-0037', 'USR-0038', 'USR-0039', 'USR-0040', 'USR-0041', 'USR-0042', 'USR-0043', 'USR-0044'] },
    { sequenceName: 'groupId', collectionName: 'mdm_user_groups', fieldName: 'groupId', prefix: 'GRP', padLength: 4, seedValues: ['GRP-0001', 'GRP-0002', 'GRP-0003', 'GRP-0004', 'GRP-0005', 'GRP-0006', 'GRP-0007', 'GRP-0008', 'GRP-0009', 'GRP-0010', 'GRP-0011', 'GRP-0012', 'GRP-0016', 'GRP-0017'] },
    { sequenceName: 'roleId', collectionName: 'mdm_roles', fieldName: 'roleId', prefix: 'ROLE', padLength: 4, seedValues: ['ROLE-0001', 'ROLE-0002', 'ROLE-0003', 'ROLE-0004', 'ROLE-0005', 'ROLE-0006', 'ROLE-0007', 'ROLE-0008', 'ROLE-0009', 'ROLE-0010', 'ROLE-0011', 'ROLE-0012', 'ROLE-0013', 'ROLE-0014', 'ROLE-0015', 'ROLE-0016', 'ROLE-0017'] },
    { sequenceName: 'moduleId', collectionName: 'mdm_modules', fieldName: 'moduleId', prefix: 'MOD', padLength: 4, seedValues: ['MOD-0001', 'MOD-0002', 'MOD-0003'] },
    { sequenceName: 'screenId', collectionName: 'mdm_screens', fieldName: 'screenId', prefix: 'SCR', padLength: 4, seedValues: ['SCR-0001', 'SCR-0002', 'SCR-0003', 'SCR-0004', 'SCR-0005', 'SCR-0006', 'SCR-0007', 'SCR-0008', 'SCR-0009', 'SCR-0010', 'SCR-0011', 'SCR-0012'] },
    { sequenceName: 'featureId', collectionName: 'mdm_features', fieldName: 'featureId', prefix: 'FEAT', padLength: 4, seedValues: ['FEAT-0001', 'FEAT-0002', 'FEAT-0003', 'FEAT-0004', 'FEAT-0005', 'FEAT-0006', 'FEAT-0007', 'FEAT-0008', 'FEAT-0009', 'FEAT-0010', 'FEAT-0011', 'FEAT-0012', 'FEAT-0013', 'FEAT-0014', 'FEAT-0015', 'FEAT-0016', 'FEAT-0017', 'FEAT-0018', 'FEAT-0019', 'FEAT-0020', 'FEAT-0021', 'FEAT-0022', 'FEAT-0023'] },
    { sequenceName: 'assignmentId', collectionName: 'mdm_user_context_assignments', fieldName: 'assignmentId', prefix: 'ASGN', padLength: 6, seedValues: ['ASGN-000001', 'ASGN-000002', 'ASGN-000003', 'ASGN-000004', 'ASGN-000005', 'ASGN-000006', 'ASGN-000007', 'ASGN-000008', 'ASGN-000009'] },
    { sequenceName: 'licenseId', collectionName: 'mdm_licenses', fieldName: 'licenseId', prefix: 'LIC', padLength: 4, seedValues: ['LIC-0001'] },
    { sequenceName: 'assetId', collectionName: 'iiot_assets', fieldName: 'assetId', prefix: 'EQP-RMG', padLength: 4, seedValues: ['EQP-RMG-0042'] },
    { sequenceName: 'tagId', collectionName: 'iiot_asset_tags', fieldName: 'tagId', prefix: 'TAG', padLength: 6, seedValues: ['TAG-000512'] },
    { sequenceName: 'thresholdId', collectionName: 'iiot_tag_thresholds', fieldName: 'thresholdId', prefix: 'THR', padLength: 6, seedValues: ['THR-001042'] },
    { sequenceName: 'requestId', collectionName: 'mdm_user_lifecycle_requests', fieldName: 'requestId', prefix: 'REQ', padLength: 6, seedValues: [] },
    { sequenceName: 'documentId', collectionName: 'dms_documents', fieldName: 'documentId', prefix: 'DOC', padLength: 6, seedValues: [] },
    { sequenceName: 'workflowId', collectionName: 'mdm_workflow_definitions', fieldName: 'workflowId', prefix: 'WFD', padLength: 4, seedValues: ['WFD-0001'] },
    { sequenceName: 'stageId', collectionName: 'mdm_workflow_stages', fieldName: 'stageId', prefix: 'WFS', padLength: 4, seedValues: ['WFS-0001', 'WFS-0002', 'WFS-0003'] },
    { sequenceName: 'actionId', collectionName: 'mdm_workflow_actions', fieldName: 'actionId', prefix: 'WFA', padLength: 4, seedValues: ['WFA-0001', 'WFA-0002', 'WFA-0003', 'WFA-0004', 'WFA-0005', 'WFA-0006'] },
    { sequenceName: 'transitionId', collectionName: 'mdm_workflow_transitions', fieldName: 'transitionId', prefix: 'WFT', padLength: 4, seedValues: ['WFT-0001', 'WFT-0002', 'WFT-0003', 'WFT-0004', 'WFT-0005', 'WFT-0006', 'WFT-0007'] },
    { sequenceName: 'assignmentId', collectionName: 'mdm_workflow_assignments', fieldName: 'assignmentId', prefix: 'WFAS', padLength: 4, seedValues: ['WFAS-0001', 'WFAS-0002', 'WFAS-0003'] }
];

for (var s = 0; s < sequenceDefinitions.length; s++) {
    initializeSequence(sequenceDefinitions[s]);
}

logInfo('Seeding Workflow MDM Definitions and Initial IIoT State Machine...');

upsertOne('mdm_workflow_definitions', { workflowCode: 'IIOT_BATCH_STAGE_WORKFLOW', version: '1.0.0' }, {
    workflowId: 'WFD-0001',
    workflowCode: 'IIOT_BATCH_STAGE_WORKFLOW',
    workflowName: 'IIoT Batch Stage Review and Approval Workflow',
    module: 'IIOT',
    entity: 'BATCH_STAGE',
    description: 'Dynamic multi-stage review and approval workflow for IIoT batch equipment execution.',
    version: '1.0.0',
    status: 'ACTIVE',
    effectiveFrom: now(),
    tenantId: 'TNT-0001',
    plantId: 'PLNT-0001',
    stageCodes: ['SUBMISSION', 'REVIEW', 'APPROVAL'],
    isActive: true,
    createdBy: 'PLATFORM_SUPER_ADMIN',
    createdAt: now(),
    updatedAt: now()
});

var workflowStages = [
    {
        stageId: 'WFS-0001',
        workflowCode: 'IIOT_BATCH_STAGE_WORKFLOW',
        workflowVersion: '1.0.0',
        stageCode: 'SUBMISSION',
        stageName: 'Production Submission',
        sequence: 1,
        assignedRole: 'PRODUCTION_OPERATOR',
        stageType: 'INITIAL',
        entryStatus: 'PENDING',
        exitStatus: 'UNDER_REVIEW',
        assignmentRule: 'ROLE_BASED',
        isMandatory: true,
        allowedActionCodes: ['SUBMIT_FOR_REVIEW', 'SUBMIT_RESPONSE'],
        tenantId: 'TNT-0001',
        plantId: 'PLNT-0001',
        isActive: true,
        createdAt: now(),
        updatedAt: now()
    },
    {
        stageId: 'WFS-0002',
        workflowCode: 'IIOT_BATCH_STAGE_WORKFLOW',
        workflowVersion: '1.0.0',
        stageCode: 'REVIEW',
        stageName: 'Quality Review',
        sequence: 2,
        assignedRole: 'PRODUCTION_REVIEWER',
        stageType: 'INTERMEDIATE',
        entryStatus: 'UNDER_REVIEW',
        exitStatus: 'REVIEWER_REVIEWED',
        assignmentRule: 'ROLE_BASED',
        isMandatory: true,
        allowedActionCodes: ['SUBMIT_FOR_APPROVAL', 'REQUEST_ADDITIONAL_INFO'],
        tenantId: 'TNT-0001',
        plantId: 'PLNT-0001',
        isActive: true,
        createdAt: now(),
        updatedAt: now()
    },
    {
        stageId: 'WFS-0003',
        workflowCode: 'IIOT_BATCH_STAGE_WORKFLOW',
        workflowVersion: '1.0.0',
        stageCode: 'APPROVAL',
        stageName: 'Final QA Approval',
        sequence: 3,
        assignedRole: 'FINAL_REVIEWER',
        stageType: 'FINAL',
        entryStatus: 'REVIEWER_REVIEWED',
        exitStatus: 'APPROVED',
        assignmentRule: 'ROLE_BASED',
        isMandatory: true,
        allowedActionCodes: ['APPROVE', 'REQUEST_ADDITIONAL_INFO', 'DEFER'],
        tenantId: 'TNT-0001',
        plantId: 'PLNT-0001',
        isActive: true,
        createdAt: now(),
        updatedAt: now()
    }
];
for (var st = 0; st < workflowStages.length; st++) {
    upsertOne('mdm_workflow_stages', { workflowCode: workflowStages[st].workflowCode, stageCode: workflowStages[st].stageCode }, workflowStages[st]);
}

var workflowActions = [
    {
        actionId: 'WFA-0001',
        actionCode: 'SUBMIT_FOR_REVIEW',
        actionName: 'Submit for Review',
        displayName: 'Submit for Review',
        actionType: 'SUBMIT',
        applicableRole: 'PRODUCTION_OPERATOR',
        requiresEsign: true,
        requiresComment: false,
        requiresJustification: false,
        requiresAdditionalInfo: false,
        requiresResponse: false,
        requiresUserSelection: false,
        requiresConfirmation: true,
        tenantId: 'TNT-0001',
        isActive: true,
        createdAt: now(),
        updatedAt: now()
    },
    {
        actionId: 'WFA-0002',
        actionCode: 'SUBMIT_FOR_APPROVAL',
        actionName: 'Submit for Approval',
        displayName: 'Submit for Approval',
        actionType: 'REVIEW',
        applicableRole: 'PRODUCTION_REVIEWER',
        requiresEsign: true,
        requiresComment: true,
        requiresJustification: false,
        requiresAdditionalInfo: false,
        requiresResponse: false,
        requiresUserSelection: false,
        requiresConfirmation: true,
        tenantId: 'TNT-0001',
        isActive: true,
        createdAt: now(),
        updatedAt: now()
    },
    {
        actionId: 'WFA-0003',
        actionCode: 'APPROVE',
        actionName: 'Approve',
        displayName: 'Approve',
        actionType: 'APPROVE',
        applicableRole: 'FINAL_REVIEWER',
        requiresEsign: true,
        requiresComment: true,
        requiresJustification: false,
        requiresAdditionalInfo: false,
        requiresResponse: false,
        requiresUserSelection: false,
        requiresConfirmation: true,
        tenantId: 'TNT-0001',
        isActive: true,
        createdAt: now(),
        updatedAt: now()
    },
    {
        actionId: 'WFA-0004',
        actionCode: 'REQUEST_ADDITIONAL_INFO',
        actionName: 'Request Additional Information',
        displayName: 'Request Additional Information',
        actionType: 'RETURN',
        applicableRole: 'PRODUCTION_REVIEWER',
        requiresEsign: true,
        requiresComment: true,
        requiresJustification: false,
        requiresAdditionalInfo: true,
        requiresResponse: false,
        requiresUserSelection: false,
        requiresConfirmation: true,
        tenantId: 'TNT-0001',
        isActive: true,
        createdAt: now(),
        updatedAt: now()
    },
    {
        actionId: 'WFA-0005',
        actionCode: 'DEFER',
        actionName: 'Defer',
        displayName: 'Defer',
        actionType: 'DEFER',
        applicableRole: 'FINAL_REVIEWER',
        requiresEsign: true,
        requiresComment: true,
        requiresJustification: false,
        requiresAdditionalInfo: false,
        requiresResponse: false,
        requiresUserSelection: false,
        requiresConfirmation: true,
        tenantId: 'TNT-0001',
        isActive: true,
        createdAt: now(),
        updatedAt: now()
    },
    {
        actionId: 'WFA-0006',
        actionCode: 'SUBMIT_RESPONSE',
        actionName: 'Submit Response',
        displayName: 'Submit Response',
        actionType: 'RESPONSE',
        applicableRole: 'PRODUCTION_OPERATOR',
        requiresEsign: true,
        requiresComment: true,
        requiresJustification: false,
        requiresAdditionalInfo: false,
        requiresResponse: true,
        requiresUserSelection: false,
        requiresConfirmation: true,
        tenantId: 'TNT-0001',
        isActive: true,
        createdAt: now(),
        updatedAt: now()
    },
    // Legacy aliases for backward test compatibility
    {
        actionId: 'WFA-0007',
        actionCode: 'SEND_FOR_REVIEW',
        actionName: 'Send for Review',
        displayName: 'Submit for Review',
        actionType: 'SUBMIT',
        applicableRole: 'PRODUCTION_OPERATOR',
        requiresEsign: true,
        requiresComment: false,
        requiresJustification: false,
        requiresUserSelection: false,
        requiresConfirmation: true,
        tenantId: 'TNT-0001',
        isActive: true,
        createdAt: now(),
        updatedAt: now()
    },
    {
        actionId: 'WFA-0008',
        actionCode: 'SEND_FOR_APPROVAL',
        actionName: 'Send for Approval',
        displayName: 'Submit for Approval',
        actionType: 'REVIEW',
        applicableRole: 'PRODUCTION_REVIEWER',
        requiresEsign: true,
        requiresComment: true,
        requiresJustification: false,
        requiresUserSelection: false,
        requiresConfirmation: true,
        tenantId: 'TNT-0001',
        isActive: true,
        createdAt: now(),
        updatedAt: now()
    },
    {
        actionId: 'WFA-0009',
        actionCode: 'REJECT',
        actionName: 'Request Additional Information (Reject)',
        displayName: 'Request Additional Information',
        actionType: 'REJECT',
        applicableRole: 'PRODUCTION_REVIEWER',
        requiresEsign: true,
        requiresComment: true,
        requiresJustification: true,
        requiresUserSelection: false,
        requiresConfirmation: true,
        tenantId: 'TNT-0001',
        isActive: true,
        createdAt: now(),
        updatedAt: now()
    },
    {
        actionId: 'WFA-0010',
        actionCode: 'SUBMIT_JUSTIFICATION',
        actionName: 'Submit Response & Resubmit',
        displayName: 'Submit Response',
        actionType: 'JUSTIFY',
        applicableRole: 'PRODUCTION_OPERATOR',
        requiresEsign: true,
        requiresComment: true,
        requiresJustification: true,
        requiresUserSelection: false,
        requiresConfirmation: true,
        tenantId: 'TNT-0001',
        isActive: true,
        createdAt: now(),
        updatedAt: now()
    }
];
for (var ac = 0; ac < workflowActions.length; ac++) {
    upsertOne('mdm_workflow_actions', { actionCode: workflowActions[ac].actionCode }, workflowActions[ac]);
}

var workflowTransitions = [
    // Canonical transitions
    {
        transitionId: 'WFT-0001',
        workflowCode: 'IIOT_BATCH_STAGE_WORKFLOW',
        workflowVersion: '1.0.0',
        fromStageCode: 'SUBMISSION',
        actionCode: 'SUBMIT_FOR_REVIEW',
        toStageCode: 'REVIEW',
        resultingStatus: 'UNDER_REVIEW',
        tenantId: 'TNT-0001',
        isActive: true,
        createdAt: now(),
        updatedAt: now()
    },
    {
        transitionId: 'WFT-0002',
        workflowCode: 'IIOT_BATCH_STAGE_WORKFLOW',
        workflowVersion: '1.0.0',
        fromStageCode: 'SUBMISSION',
        actionCode: 'SUBMIT_RESPONSE',
        toStageCode: 'REVIEW',
        resultingStatus: 'UNDER_REVIEW',
        tenantId: 'TNT-0001',
        isActive: true,
        createdAt: now(),
        updatedAt: now()
    },
    {
        transitionId: 'WFT-0003',
        workflowCode: 'IIOT_BATCH_STAGE_WORKFLOW',
        workflowVersion: '1.0.0',
        fromStageCode: 'REVIEW',
        actionCode: 'SUBMIT_FOR_APPROVAL',
        toStageCode: 'APPROVAL',
        resultingStatus: 'REVIEWER_REVIEWED',
        tenantId: 'TNT-0001',
        isActive: true,
        createdAt: now(),
        updatedAt: now()
    },
    {
        transitionId: 'WFT-0004',
        workflowCode: 'IIOT_BATCH_STAGE_WORKFLOW',
        workflowVersion: '1.0.0',
        fromStageCode: 'REVIEW',
        actionCode: 'REQUEST_ADDITIONAL_INFO',
        toStageCode: 'SUBMISSION',
        resultingStatus: 'RETURNED_TO_OPERATOR',
        returnStageCode: 'SUBMISSION',
        tenantId: 'TNT-0001',
        isActive: true,
        createdAt: now(),
        updatedAt: now()
    },
    {
        transitionId: 'WFT-0005',
        workflowCode: 'IIOT_BATCH_STAGE_WORKFLOW',
        workflowVersion: '1.0.0',
        fromStageCode: 'APPROVAL',
        actionCode: 'APPROVE',
        toStageCode: 'COMPLETED',
        resultingStatus: 'APPROVED',
        tenantId: 'TNT-0001',
        isActive: true,
        createdAt: now(),
        updatedAt: now()
    },
    {
        transitionId: 'WFT-0006',
        workflowCode: 'IIOT_BATCH_STAGE_WORKFLOW',
        workflowVersion: '1.0.0',
        fromStageCode: 'APPROVAL',
        actionCode: 'REQUEST_ADDITIONAL_INFO',
        toStageCode: 'SUBMISSION',
        resultingStatus: 'RETURNED_TO_OPERATOR',
        returnStageCode: 'SUBMISSION',
        tenantId: 'TNT-0001',
        isActive: true,
        createdAt: now(),
        updatedAt: now()
    },
    {
        transitionId: 'WFT-0007',
        workflowCode: 'IIOT_BATCH_STAGE_WORKFLOW',
        workflowVersion: '1.0.0',
        fromStageCode: 'APPROVAL',
        actionCode: 'DEFER',
        toStageCode: 'APPROVAL',
        resultingStatus: 'DEFERRED',
        tenantId: 'TNT-0001',
        isActive: true,
        createdAt: now(),
        updatedAt: now()
    },
    // Legacy transitions for test suite compatibility
    {
        transitionId: 'WFT-0008',
        workflowCode: 'IIOT_BATCH_STAGE_WORKFLOW',
        workflowVersion: '1.0.0',
        fromStageCode: 'SUBMISSION',
        actionCode: 'SEND_FOR_REVIEW',
        toStageCode: 'REVIEW',
        resultingStatus: 'UNDER_REVIEW',
        tenantId: 'TNT-0001',
        isActive: true,
        createdAt: now(),
        updatedAt: now()
    },
    {
        transitionId: 'WFT-0009',
        workflowCode: 'IIOT_BATCH_STAGE_WORKFLOW',
        workflowVersion: '1.0.0',
        fromStageCode: 'SUBMISSION',
        actionCode: 'SUBMIT_JUSTIFICATION',
        toStageCode: 'REVIEW',
        resultingStatus: 'UNDER_REVIEW',
        tenantId: 'TNT-0001',
        isActive: true,
        createdAt: now(),
        updatedAt: now()
    },
    {
        transitionId: 'WFT-0010',
        workflowCode: 'IIOT_BATCH_STAGE_WORKFLOW',
        workflowVersion: '1.0.0',
        fromStageCode: 'REVIEW',
        actionCode: 'SEND_FOR_APPROVAL',
        toStageCode: 'APPROVAL',
        resultingStatus: 'REVIEWER_REVIEWED',
        tenantId: 'TNT-0001',
        isActive: true,
        createdAt: now(),
        updatedAt: now()
    },
    {
        transitionId: 'WFT-0011',
        workflowCode: 'IIOT_BATCH_STAGE_WORKFLOW',
        workflowVersion: '1.0.0',
        fromStageCode: 'REVIEW',
        actionCode: 'REJECT',
        toStageCode: 'SUBMISSION',
        resultingStatus: 'RETURNED_TO_OPERATOR',
        returnStageCode: 'SUBMISSION',
        tenantId: 'TNT-0001',
        isActive: true,
        createdAt: now(),
        updatedAt: now()
    },
    {
        transitionId: 'WFT-0012',
        workflowCode: 'IIOT_BATCH_STAGE_WORKFLOW',
        workflowVersion: '1.0.0',
        fromStageCode: 'APPROVAL',
        actionCode: 'REJECT',
        toStageCode: 'SUBMISSION',
        resultingStatus: 'RETURNED_TO_OPERATOR',
        returnStageCode: 'SUBMISSION',
        tenantId: 'TNT-0001',
        isActive: true,
        createdAt: now(),
        updatedAt: now()
    }
];
for (var tr = 0; tr < workflowTransitions.length; tr++) {
    upsertOne('mdm_workflow_transitions', { workflowCode: workflowTransitions[tr].workflowCode, fromStageCode: workflowTransitions[tr].fromStageCode, actionCode: workflowTransitions[tr].actionCode }, workflowTransitions[tr]);
}

var workflowAssignments = [
    {
        assignmentId: 'WFAS-0001',
        workflowCode: 'IIOT_BATCH_STAGE_WORKFLOW',
        stageCode: 'SUBMISSION',
        roleCode: 'PRODUCTION_OPERATOR',
        eligibleUserRule: 'ALL_IN_ROLE',
        assignmentRule: 'ROLE_BASED',
        tenantId: 'TNT-0001',
        plantId: 'PLNT-0001',
        isActive: true,
        createdAt: now(),
        updatedAt: now()
    },
    {
        assignmentId: 'WFAS-0002',
        workflowCode: 'IIOT_BATCH_STAGE_WORKFLOW',
        stageCode: 'REVIEW',
        roleCode: 'PRODUCTION_REVIEWER',
        eligibleUserRule: 'ALL_IN_ROLE',
        assignmentRule: 'ROLE_BASED',
        tenantId: 'TNT-0001',
        plantId: 'PLNT-0001',
        isActive: true,
        createdAt: now(),
        updatedAt: now()
    },
    {
        assignmentId: 'WFAS-0003',
        workflowCode: 'IIOT_BATCH_STAGE_WORKFLOW',
        stageCode: 'APPROVAL',
        roleCode: 'FINAL_REVIEWER',
        eligibleUserRule: 'ALL_IN_ROLE',
        assignmentRule: 'ROLE_BASED',
        tenantId: 'TNT-0001',
        plantId: 'PLNT-0001',
        isActive: true,
        createdAt: now(),
        updatedAt: now()
    }
];
for (var asg = 0; asg < workflowAssignments.length; asg++) {
    upsertOne('mdm_workflow_assignments', { workflowCode: workflowAssignments[asg].workflowCode, stageCode: workflowAssignments[asg].stageCode }, workflowAssignments[asg]);
}

logInfo('Seeding MDM Print Management permissions and delegations...');
var printPermissionsSeed = [
    {
        tenantId: 'TNT-0001',
        targetType: 'ROLE',
        targetId: 'ROLE-0001',
        targetName: 'Super Admin',
        targetCode: 'SUPER_ADMIN',
        module: '*',
        reportType: 'ALL',
        allowedActions: ['VIEW', 'PRINT', 'REPRINT', 'MANAGE_PERMISSIONS', 'PRINT_AUDIT'],
        deniedActions: [],
        isActive: true,
        createdBy: 'SYSTEM',
        createdAt: now(),
        updatedBy: 'SYSTEM',
        updatedAt: now(),
        remarks: 'Universal Super Admin print and delegation authority'
    },
    {
        tenantId: 'TNT-0001',
        targetType: 'ROLE',
        targetId: 'ROLE-0017',
        targetName: 'Final Reviewer',
        targetCode: 'FINAL_REVIEWER',
        module: 'IIOT',
        reportType: 'BATCH_DOSSIER',
        allowedActions: ['VIEW', 'PRINT', 'REPRINT', 'PRINT_AUDIT'],
        deniedActions: [],
        isActive: true,
        createdBy: 'SYSTEM',
        createdAt: now(),
        updatedBy: 'SYSTEM',
        updatedAt: now(),
        remarks: 'Final Reviewer full print authorization on IIOT Batch Dossier'
    },
    {
        tenantId: 'TNT-0001',
        targetType: 'ROLE',
        targetId: 'ROLE-0017',
        targetName: 'Final Reviewer',
        targetCode: 'FINAL_REVIEWER',
        module: 'L2_INTEGRATION',
        reportType: 'ALL',
        allowedActions: ['VIEW', 'PRINT', 'REPRINT', 'PRINT_AUDIT'],
        deniedActions: [],
        isActive: true,
        createdBy: 'SYSTEM',
        createdAt: now(),
        updatedBy: 'SYSTEM',
        updatedAt: now(),
        remarks: 'Final Reviewer full print authorization on L2 Integration Reports'
    },
    {
        tenantId: 'TNT-0001',
        targetType: 'ROLE',
        targetId: 'ROLE-0016',
        targetName: 'Production Reviewer',
        targetCode: 'PRODUCTION_REVIEWER',
        module: 'IIOT',
        reportType: 'BATCH_DOSSIER',
        allowedActions: ['VIEW'],
        deniedActions: [],
        isActive: true,
        createdBy: 'SYSTEM',
        createdAt: now(),
        updatedBy: 'SYSTEM',
        updatedAt: now(),
        remarks: 'Production Reviewer read-only view authorization'
    },
    {
        tenantId: 'TNT-0001',
        targetType: 'ROLE',
        targetId: 'ROLE-0009',
        targetName: 'Shift Supervisor',
        targetCode: 'SHIFT_SUPERVISOR',
        module: 'IIOT',
        reportType: 'BATCH_DOSSIER',
        allowedActions: ['VIEW', 'PRINT'],
        deniedActions: [],
        isActive: true,
        createdBy: 'SYSTEM',
        createdAt: now(),
        updatedBy: 'SYSTEM',
        updatedAt: now(),
        remarks: 'Shift Supervisor initial print authorization (no reprint)'
    },
    {
        tenantId: 'TNT-0001',
        targetType: 'ROLE',
        targetId: 'ROLE-0008',
        targetName: 'Production Operator',
        targetCode: 'PRODUCTION_OPERATOR',
        module: 'IIOT',
        reportType: 'BATCH_DOSSIER',
        allowedActions: ['VIEW'],
        deniedActions: [],
        isActive: true,
        createdBy: 'SYSTEM',
        createdAt: now(),
        updatedBy: 'SYSTEM',
        updatedAt: now(),
        remarks: 'Production Operator view-only authorization'
    },
    {
        tenantId: 'TNT-0001',
        targetType: 'ROLE',
        targetId: 'ROLE-0014',
        targetName: 'Document Controller',
        targetCode: 'DOCUMENT_CONTROLLER',
        module: '*',
        reportType: 'ALL',
        allowedActions: ['VIEW', 'PRINT', 'REPRINT', 'PRINT_AUDIT'],
        deniedActions: [],
        isActive: true,
        createdBy: 'SYSTEM',
        createdAt: now(),
        updatedBy: 'SYSTEM',
        updatedAt: now(),
        remarks: 'Document Controller archival and controlled print privileges'
    }
];

for (var pIdx = 0; pIdx < printPermissionsSeed.length; pIdx++) {
    var pItem = printPermissionsSeed[pIdx];
    upsertOne('mdm_print_permissions', {
        tenantId: pItem.tenantId,
        targetType: pItem.targetType,
        targetId: pItem.targetId,
        module: pItem.module,
        reportType: pItem.reportType
    }, pItem);
}

// Seed initial delegation from Super Admin to IT Admin for IIOT module
upsertOne('mdm_print_delegations', {
    tenantId: 'TNT-0001',
    delegateeType: 'ROLE',
    delegateeId: 'ROLE-0002'
}, {
    tenantId: 'TNT-0001',
    delegateeType: 'ROLE',
    delegateeId: 'ROLE-0002',
    delegateeName: 'IT Admin',
    allowedModules: ['IIOT'],
    canSubDelegate: false,
    delegatedBy: 'SUPER_ADMIN',
    delegatedAt: now(),
    expiresAt: null,
    isActive: true,
    remarks: 'Initial delegation of IIOT print management authority to IT Admin role'
});

logInfo('Loading IIOT seed data...');
runIiotSeedScript();

print('========================================');
print('Database initialization complete');
print('Collections, validators, sequences and default seed data aligned');
print('========================================');
