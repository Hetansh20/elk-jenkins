pipeline {
    agent any

    options {
        disableConcurrentBuilds()
        timestamps()
        timeout(time: 60, unit: 'MINUTES')
        skipDefaultCheckout(true)
        buildDiscarder(logRotator(numToKeepStr: '20'))
    }

    parameters {
        booleanParam(
            name: 'DEPLOY',
            defaultValue: false,
            description: 'Request controlled production deployment'
        )
    }

    environment {
        DEPLOY_DIR = '/data/devops/elk-jenkins'
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
            }
        }

        stage('Validate Repository') {
            steps {
                sh '''
                    set -eu
                    git diff --check HEAD
                    bash -n deploy.sh
                    bash -n scripts/setup.sh
                    bash -n scripts/rollback.sh
                    python3 -m py_compile scripts/initialize_elk.py
                    echo "Repository validation: PASS"
                '''
            }
        }

        stage('Deployment Preflight') {
            steps {
                sh '''
                    set -eu

                    EXPECTED=$(git rev-parse HEAD)

                    cd "$DEPLOY_DIR"

                    test "$(git rev-parse HEAD)" = "$EXPECTED"
                    test -z "$(git status --porcelain)"

                    bash deploy.sh
                '''
            }
        }


        stage('End-to-End Ingestion Verification') {
            steps {
                dir(env.DEPLOY_DIR) {
                    sh 'python3 scripts/verify_ingestion.py'
                }
            }
        }

        stage('Controlled Deployment') {
            when {
                expression { params.DEPLOY }
            }

            steps {
                input message: 'Approve ELK production deployment?',
                      ok: 'Approve Deployment'

                sh '''
                    set -eu

                    EXPECTED=$(git rev-parse HEAD)

                    cd "$DEPLOY_DIR"

                    bash deploy.sh --deploy "$EXPECTED"
                '''
            }
        }
    }

    post {
        success {
            echo 'ELK validation completed successfully.'
        }

        failure {
            echo 'ELK pipeline failed.'
        }

        always {
            echo 'Pipeline execution completed.'
        }
    }
}
